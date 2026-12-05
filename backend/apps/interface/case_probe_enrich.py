"""对话生成用例后：探针请求 + 响应摘要 + 第二段 LLM 生成断言。"""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import close_old_connections

from langraph.interface.openai_client import get_openai_client

from .case_probe import ProbeResult, find_active_project, probe_case_draft, should_run_case_probe
from .case_probe_deps import draft_references_extract_vars
from .case_schema import extract_case_json_block
from .case_title import ensure_distinct_case_titles, normalize_reply_case_titles, replace_case_json_block
from .user_message_headers import extract_conversation_probe_context, extract_user_probe_context

logger = logging.getLogger(__name__)

# 平台约定：responseAssert 为空对象时，执行引擎仅校验 HTTP 状态码（默认 200）
BASE_HTTP_ASSERT: dict[str, Any] = {}


def _strip_markdown_json(raw: str) -> str:
    text = (raw or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s*```$', '', text)
    return text.strip()


def _parse_assert_llm_payload(raw: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """解析第二段 LLM 输出，兼容 asserts 数组或单条 responseAssert。"""
    data = json.loads(_strip_markdown_json(raw))
    asserts_list: list[dict[str, Any]] = []

    if isinstance(data, dict):
        if isinstance(data.get('asserts'), list):
            asserts_list = data['asserts']
        elif isinstance(data.get('responseAssert'), dict):
            asserts_list = [{'title': items[0].get('title') if items else '', 'responseAssert': data['responseAssert']}]
        elif isinstance(data.get('response_assert'), dict):
            asserts_list = [
                {'title': items[0].get('title') if items else '', 'responseAssert': data['response_assert']}
            ]
        elif data and 'asserts' not in data and len(items) == 1:
            # 模型直接返回断言键值（无 asserts 包装）
            asserts_list = [{'title': items[0].get('title', ''), 'responseAssert': data}]
    elif isinstance(data, list):
        asserts_list = data

    by_title: dict[str, dict[str, Any]] = {}
    by_index: list[dict[str, Any]] = []
    for row in asserts_list:
        if not isinstance(row, dict):
            by_index.append({})
            continue
        ra = row.get('responseAssert') or row.get('response_assert')
        if not isinstance(ra, dict):
            by_index.append({})
            continue
        title = str(row.get('title') or '').strip()
        if title:
            by_title[title] = ra
        by_index.append(ra)

    out: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        title = str(item.get('title') or '').strip()
        ra = by_title.get(title)
        if ra is None and i < len(by_index):
            ra = by_index[i]
        out.append(ra if isinstance(ra, dict) else {})
    return out


def _generate_asserts_batch(
    items: list[dict[str, Any]],
    *,
    model_name: str,
    api_key: str,
) -> list[dict[str, Any]]:
    if not items:
        return []
    if not api_key:
        logger.warning('OPENAI_API_KEY 未配置，跳过第二段断言生成，将使用基础断言 HTTP 200')
        return [dict(BASE_HTTP_ASSERT) for _ in items]

    from langraph.interface.prompts.interface_assert_prompt import (
        INTERFACE_ASSERT_FROM_SUMMARY_PROMPT,
    )

    client = get_openai_client(api_key=api_key)
    user_payload = json.dumps({'cases': items}, ensure_ascii=False, indent=2)
    create_kwargs: dict[str, Any] = {
        'model': model_name,
        'messages': [
            {'role': 'system', 'content': INTERFACE_ASSERT_FROM_SUMMARY_PROMPT},
            {
                'role': 'user',
                'content': '请根据下列用例与响应摘要生成 asserts 列表：\n' + user_payload,
            },
        ],
        'temperature': 0.2,
        'max_tokens': 2048,
    }
    # gpt-4o 系列支持 json_object；不支持时回退普通模式
    try:
        try:
            completion = client.chat.completions.create(
                **create_kwargs,
                response_format={'type': 'json_object'},
            )
        except Exception as fmt_exc:
            logger.info('response_format=json_object 不可用，回退普通模式: %s', fmt_exc)
            completion = client.chat.completions.create(**create_kwargs)
        raw = (completion.choices[0].message.content or '').strip()
        if not raw:
            logger.warning('第二段断言 LLM 返回空内容')
            return [dict(BASE_HTTP_ASSERT) for _ in items]
        parsed = _parse_assert_llm_payload(raw, items)
        logger.info('第二段断言 LLM 解析成功 %s 条', len(parsed))
        return parsed
    except json.JSONDecodeError as exc:
        snippet = raw[:500] if 'raw' in locals() else ''
        logger.warning('第二段断言 LLM 返回非 JSON: %s · raw=%s', exc, snippet)
        return [dict(BASE_HTTP_ASSERT) for _ in items]
    except Exception:
        logger.exception('第二段断言 LLM 调用失败')
        return [dict(BASE_HTTP_ASSERT) for _ in items]


def _resolve_probe_display_body(probe) -> Any:
    body = probe.response_body
    if body is not None:
        return body
    text = (getattr(probe, 'response_text', '') or '').strip()
    if not text and isinstance(probe.response_body, dict):
        raw = probe.response_body.get('_raw_text')
        if isinstance(raw, str) and raw.strip():
            text = raw.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _apply_probe_result_to_case(case: dict[str, Any], probe) -> None:
    from .response_summary import build_response_display

    if probe.error:
        case['probeError'] = probe.error

    case['responseSummary'] = build_response_display(
        probe.status_code,
        _resolve_probe_display_body(probe),
        probe_error=probe.error or '',
    )


def _extract_draft_response_assert(raw: dict[str, Any]) -> dict[str, Any]:
    """对话 case-json 中用户/模型已写的断言草稿（探针 enrich 前）。"""
    ra = raw.get('responseAssert') if isinstance(raw, dict) else None
    if ra is None:
        ra = raw.get('response_assert')
    if isinstance(ra, str):
        try:
            ra = json.loads(ra)
        except json.JSONDecodeError:
            return {}
    if not isinstance(ra, dict) or not ra:
        return {}
    return dict(ra)


def _merge_generated_with_draft(
    generated: dict[str, Any] | None,
    draft: dict[str, Any] | None,
) -> dict[str, Any]:
    """草稿键优先，避免第二段 LLM 覆盖用户本轮要求的断言字段。"""
    base = dict(generated) if isinstance(generated, dict) and generated else {}
    if isinstance(draft, dict) and draft:
        base.update(draft)
    return base


def _normalize_response_assert(
    ra: dict[str, Any] | None,
    summary: dict[str, Any] | None,
    *,
    body: Any = None,
) -> dict[str, Any]:
    """纠正常见误写，并按探针响应剔除无依据的断言键。"""
    from .response_assert_filter import filter_response_assert_to_evidence

    if not ra or not isinstance(ra, dict):
        return {}
    out = dict(ra)
    sm = summary if isinstance(summary, dict) else {}
    if 'data.list' in out:
        has_data_len = 'data_len' in sm
        has_list_len = 'data.list_len' in sm
        if has_data_len and not has_list_len:
            value = out.pop('data.list')
            out.setdefault('data', value)
    return filter_response_assert_to_evidence(out, summary=sm, body=body)


def _finalize_response_assert(probe_ok: bool, generated: dict[str, Any] | None) -> dict[str, Any]:
    """探针成功：LLM 体断言 + 默认 HTTP 200（空对象表示仅校验状态码）。"""
    if not probe_ok:
        return dict(BASE_HTTP_ASSERT)
    if generated:
        return generated
    return dict(BASE_HTTP_ASSERT)


@dataclass
class _ProbeEnrichRow:
    order: int
    case: dict[str, Any]
    probe: ProbeResult
    draft_assert: dict[str, Any]
    skip: bool


def _probe_one_raw_case(
    order: int,
    raw: Any,
    *,
    project,
    user,
    user_headers: dict[str, str] | None = None,
    probe_origin: str | None = None,
) -> _ProbeEnrichRow | None:
    close_old_connections()
    try:
        if not isinstance(raw, dict):
            return None
        draft_assert = _extract_draft_response_assert(raw)
        case = dict(raw)
        case.setdefault('responseAssert', case.get('responseAssert') or dict(BASE_HTTP_ASSERT))
        if not draft_references_extract_vars(case):
            case['preCase'] = ''
        try:
            probe = probe_case_draft(
                project,
                case,
                user=user,
                user_headers=user_headers,
                probe_origin=probe_origin,
            )
        except Exception as exc:
            logger.exception('单条用例探针异常 order=%s', order)
            err = f'探针执行异常: {exc}'
            probe = ProbeResult(
                ok=False,
                status_code=0,
                summary={'status': 0, 'probe_error': err},
                error=err,
            )
        _apply_probe_result_to_case(case, probe)
        return _ProbeEnrichRow(order=order, case=case, probe=probe, draft_assert=draft_assert, skip=False)
    finally:
        close_old_connections()


def _run_probe_batch(
    raw_cases: list[Any],
    *,
    start_order: int,
    project,
    user,
    user_headers: dict[str, str] | None = None,
    probe_origin: str | None = None,
) -> list[_ProbeEnrichRow]:
    if not raw_cases:
        return []
    workers = max(
        1,
        min(int(getattr(settings, 'CASE_PROBE_WORKERS', 5)), len(raw_cases)),
    )
    probe_rows: list[_ProbeEnrichRow] = []
    if workers <= 1:
        for offset, raw in enumerate(raw_cases):
            row = _probe_one_raw_case(
                start_order + offset,
                raw,
                project=project,
                user=user,
                user_headers=user_headers,
                probe_origin=probe_origin,
            )
            if row:
                probe_rows.append(row)
        return probe_rows

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                _probe_one_raw_case,
                start_order + offset,
                raw,
                project=project,
                user=user,
                user_headers=user_headers,
                probe_origin=probe_origin,
            ): start_order + offset
            for offset, raw in enumerate(raw_cases)
        }
        for fut in as_completed(futures):
            row = fut.result()
            if row:
                probe_rows.append(row)
    probe_rows.sort(key=lambda r: r.order)
    return probe_rows


def _apply_draft_response_assert(
    case: dict[str, Any],
    probe: ProbeResult,
    draft_assert: dict[str, Any],
    *,
    replace_only: bool,
) -> None:
    body = _resolve_probe_display_body(probe)
    if replace_only and draft_assert:
        case['responseAssert'] = _normalize_response_assert(
            draft_assert, probe.summary, body=body
        ) or dict(BASE_HTTP_ASSERT)
        return
    merged = (
        _merge_generated_with_draft(dict(BASE_HTTP_ASSERT), draft_assert)
        if draft_assert
        else dict(BASE_HTTP_ASSERT)
    )
    case['responseAssert'] = _normalize_response_assert(merged, probe.summary, body=body)


def _merge_probe_rows_into_enriched(
    probe_rows: list[_ProbeEnrichRow],
    enriched: list[dict[str, Any]],
    assert_inputs: list[dict[str, Any]],
    assert_target_indices: list[int],
    draft_assert_by_enriched_idx: dict[int, dict[str, Any]],
    *,
    allow_assert_llm: bool,
    assert_replace_only: bool = False,
) -> None:
    for row in probe_rows:
        case = row.case
        probe = row.probe
        draft_assert = row.draft_assert
        skip_assert_llm = assert_replace_only and bool(draft_assert)
        if (
            allow_assert_llm
            and probe.ok
            and probe.summary
            and not probe.summary.get('probe_error')
            and not skip_assert_llm
        ):
            enriched_idx = len(enriched)
            assert_inputs.append(
                {
                    'title': case.get('title'),
                    'url': case.get('url'),
                    'method': case.get('method'),
                    'responseSummary': probe.summary,
                    'responseBody': _resolve_probe_display_body(probe),
                    'draftResponseAssert': draft_assert,
                }
            )
            assert_target_indices.append(enriched_idx)
            if draft_assert:
                draft_assert_by_enriched_idx[enriched_idx] = draft_assert
        else:
            _apply_draft_response_assert(
                case,
                probe,
                draft_assert,
                replace_only=skip_assert_llm,
            )
        enriched.append(case)


def enrich_reply_with_probe(
    reply: str,
    *,
    user,
    project_name: str,
    system_name: str,
    model_name: str,
    api_key: str,
    user_message: str = '',
    edit_case_id: int | None = None,
    conversation=None,
) -> str:
    from .case_edit_intent import (
        extract_requested_case_title,
        inherit_probe_fields_from_history,
        is_broken_case_title,
        reconcile_case_title,
        should_skip_auto_case_titles,
        should_skip_probe_rerun,
        user_wants_assert_replace_only,
    )
    from .case_probe_deps import sanitize_independent_case_draft
    from .conversation_intent import user_requests_case_chaining

    data = extract_case_json_block(reply)
    if not data or not isinstance(data.get('cases'), list) or not data['cases']:
        return reply

    project = find_active_project(user, project_name, system_name)
    forced_title = extract_requested_case_title(user_message)
    skip_auto_titles = should_skip_auto_case_titles(
        [c for c in data['cases'] if isinstance(c, dict)],
        user_message=user_message,
        edit_case_id=edit_case_id,
    )
    if not should_run_case_probe(project_name, system_name, project):
        return normalize_reply_case_titles(
            reply,
            model_name=model_name,
            api_key=api_key,
            skip_auto_titles=skip_auto_titles,
            forced_title=forced_title,
            user_message=user_message,
        )

    max_cases = int(getattr(settings, 'CASE_PROBE_MAX_CASES', 30))
    all_raw = [dict(c) for c in data['cases'] if isinstance(c, dict)]
    allow_chaining = user_requests_case_chaining(user_message)
    if not allow_chaining:
        all_raw = [sanitize_independent_case_draft(c) for c in all_raw]
    if not skip_auto_titles:
        ensure_distinct_case_titles(all_raw, model_name=model_name, api_key=api_key)
    else:
        from .case_title import build_case_title

        for case in all_raw:
            title = (case.get('title') or '').strip()
            if title and not is_broken_case_title(title):
                continue
            case['title'] = build_case_title(
                url=str(case.get('url') or ''),
                method=str(case.get('method') or 'POST'),
                request_params=case.get('requestParams')
                if case.get('requestParams') is not None
                else case.get('request_params'),
            )
    if forced_title and all_raw:
        all_raw[0]['title'] = forced_title[:256]

    assert_replace_only = user_wants_assert_replace_only(user_message)

    if should_skip_probe_rerun(
        user_message,
        edit_case_id=edit_case_id,
        cases=all_raw,
    ) and conversation is not None:
        enriched: list[dict[str, Any]] = []
        for raw in all_raw:
            case = inherit_probe_fields_from_history(conversation, dict(raw))
            if assert_replace_only:
                draft_assert = _extract_draft_response_assert(raw)
                if draft_assert:
                    case['responseAssert'] = draft_assert
            if forced_title:
                case['title'] = forced_title[:256]
            if edit_case_id:
                case['caseId'] = edit_case_id
            enriched.append(case)
        for case in enriched:
            reconcile_case_title(
                case,
                user_message=user_message,
                reply=reply,
                forced_title=forced_title,
            )
        return replace_case_json_block(reply, enriched)

    primary_raw = all_raw[:max_cases]
    overflow_raw = all_raw[max_cases:]
    enriched = []
    assert_inputs: list[dict[str, Any]] = []
    assert_target_indices: list[int] = []
    draft_assert_by_enriched_idx: dict[int, dict[str, Any]] = {}

    user_headers, probe_origin = extract_user_probe_context(user_message)
    if user_headers is None and conversation is not None:
        conv_headers, conv_origin = extract_conversation_probe_context(conversation)
        if conv_headers is not None:
            user_headers = conv_headers
        if probe_origin is None:
            probe_origin = conv_origin

    primary_rows = _run_probe_batch(
        primary_raw,
        start_order=0,
        project=project,
        user=user,
        user_headers=user_headers,
        probe_origin=probe_origin,
    )
    _merge_probe_rows_into_enriched(
        primary_rows,
        enriched,
        assert_inputs,
        assert_target_indices,
        draft_assert_by_enriched_idx,
        allow_assert_llm=True,
        assert_replace_only=assert_replace_only,
    )

    if assert_inputs:
        asserts = _generate_asserts_batch(assert_inputs, model_name=model_name, api_key=api_key)
        for j, idx in enumerate(assert_target_indices):
            generated = asserts[j] if j < len(asserts) else None
            item = assert_inputs[j] if j < len(assert_inputs) else {}
            summary = item.get('responseSummary')
            body = item.get('responseBody')
            normalized = _normalize_response_assert(generated, summary, body=body)
            draft = draft_assert_by_enriched_idx.get(idx) or item.get('draftResponseAssert') or {}
            merged = _merge_generated_with_draft(normalized, draft)
            enriched[idx]['responseAssert'] = _finalize_response_assert(
                True,
                _normalize_response_assert(merged, summary, body=body),
            )

    if overflow_raw:
        overflow_rows = _run_probe_batch(
            overflow_raw,
            start_order=max_cases,
            project=project,
            user=user,
            user_headers=user_headers,
            probe_origin=probe_origin,
        )
        _merge_probe_rows_into_enriched(
            overflow_rows,
            enriched,
            assert_inputs,
            assert_target_indices,
            draft_assert_by_enriched_idx,
            allow_assert_llm=False,
            assert_replace_only=assert_replace_only,
        )

    if edit_case_id and enriched:
        enriched[0]['caseId'] = edit_case_id

    for case in enriched:
        reconcile_case_title(
            case,
            user_message=user_message,
            reply=reply,
            forced_title=forced_title,
        )

    return replace_case_json_block(reply, enriched)
