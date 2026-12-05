"""用例标题：自然中文短句，忽略分页参数，按 URL + 业务传参表达测试目的。"""
from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

from .case_edit_intent import is_broken_case_title
from .case_schema import CASE_JSON_BLOCK_RE, extract_case_json_block
from .project_token_cache import parse_request_params

logger = logging.getLogger(__name__)

_TITLE_MAX = 256

_PATH_SKIP = frozenset({'api', 'openapi', 'bps_ops', 'official_website', 'official', 'website'})
_PAGINATION_KEYS = frozenset({
    'page', 'pagenum', 'pageno', 'page_num', 'page_number', 'pageindex', 'page_index',
    'pagesize', 'page_size', 'size', 'limit', 'offset', 'rows', 'per_page',
    'current', 'currentpage', 'current_page', 'skip', 'take',
})
_SEARCH_KEYS = frozenset({
    'search_key', 'searchkey', 'keyword', 'keywords', 'query', 'q', 'search', 'key',
})
_ACTION_WORDS: dict[str, str] = {
    'list': '列表',
    'search': '搜索',
    'query': '查询',
    'create': '创建',
    'add': '新增',
    'update': '更新',
    'edit': '编辑',
    'delete': '删除',
    'remove': '删除',
    'detail': '详情',
    'info': '详情',
    'export': '导出',
    'import': '导入',
    'save': '保存',
    'submit': '提交',
    'login': '登录',
    'register': '注册',
    'batch': '批量',
}


def _normalize_key(key: str) -> str:
    return str(key or '').strip().replace('-', '_').lower()


def _is_pagination_key(key: str) -> bool:
    return _normalize_key(key) in _PAGINATION_KEYS


def _is_empty_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict)) and not value:
        return True
    return False


def _merge_request_params(url: str, request_params: Any) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    path = (url or '').strip()
    if '?' in path:
        query = urlparse(path).query
        for key, values in parse_qs(query, keep_blank_values=True).items():
            if not key:
                continue
            merged[key] = values[0] if len(values) == 1 else values
    parsed = parse_request_params(request_params)
    if isinstance(parsed, dict):
        merged.update(parsed)
    elif isinstance(parsed, list) and parsed:
        merged['_body'] = parsed
    elif parsed not in (None, '', {}):
        merged['_body'] = parsed
    return merged


def _meaningful_params(params: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in params.items():
        if str(key).startswith('_'):
            continue
        if _is_pagination_key(str(key)):
            continue
        out[str(key)] = value
    return out


def _path_segments(url: str) -> list[str]:
    path = (url or '').strip().split('?', 1)[0]
    parts = [p for p in path.strip('/').split('/') if p]
    return [
        p
        for p in parts
        if p.lower() not in _PATH_SKIP and not re.fullmatch(r'v\d+', p, flags=re.IGNORECASE)
    ]


def _resource_action_label(url: str, method: str) -> tuple[str, str]:
    segments = _path_segments(url)
    if not segments:
        return '接口', _ACTION_WORDS.get(method.lower(), method) if method else '请求'

    last = segments[-1].lower()
    action = _ACTION_WORDS.get(last, '')
    if action:
        resource = segments[-2] if len(segments) >= 2 else segments[-1]
        return resource, action

    resource = segments[-1]
    method = (method or 'POST').strip().upper()
    if method == 'GET':
        return resource, '查询'
    if method == 'POST':
        return resource, '提交'
    if method == 'PUT' or method == 'PATCH':
        return resource, '更新'
    if method == 'DELETE':
        return resource, '删除'
    return resource, '请求'


def _truncate_text(text: str, limit: int = 12) -> str:
    text = (text or '').strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + '…'


def _value_phrase(key: str, value: Any) -> str:
    norm = _normalize_key(key)
    if _is_empty_value(value):
        if norm in _SEARCH_KEYS:
            return ''
        return f'{key}为空'

    if isinstance(value, bool):
        return '有效' if value else '无效' if norm in {'is_valid', 'isvalid', 'enabled', 'active'} else ('是' if value else '否')

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        num = int(value) if isinstance(value, float) and value.is_integer() else value
        if norm in {'status', 'state', 'type', 'code'}:
            return str(num)
        return str(num)

    if isinstance(value, str):
        return _truncate_text(value)

    if isinstance(value, list):
        if not value:
            return '空'
        if len(value) <= 3 and all(isinstance(x, (str, int, float, bool)) or x is None for x in value):
            inner = '、'.join(_truncate_text(str(x), 8) for x in value if not _is_empty_value(x))
            return inner or f'{len(value)}项'
        return f'{len(value)}项'

    if isinstance(value, dict):
        return f'{len(value)}字段' if value else '空'

    return _truncate_text(str(value))


def _intent_from_params(params: dict[str, Any], *, action: str) -> str:
    meaningful = _meaningful_params(params)
    if not meaningful:
        if action in {'列表', '搜索', '查询'}:
            return '数据全量查询'
        return '默认参数'

    for key, value in meaningful.items():
        if _normalize_key(key) in _SEARCH_KEYS:
            if _is_empty_value(value):
                if action in {'列表', '搜索', '查询'}:
                    return '数据全量查询'
                return '无搜索条件'
            text = _truncate_text(str(value).strip(), 16)
            return f'关键词「{text}」查询'

    if len(meaningful) == 1:
        key, value = next(iter(meaningful.items()))
        phrase = _value_phrase(key, value)
        if phrase:
            label = _normalize_key(key)
            if label in {'is_valid', 'isvalid'}:
                return '有效数据查询' if value in (1, True, '1', 'true') else '无效数据查询'
            if label in {'status', 'state', 'type'}:
                return f'{key}为{phrase}查询'
            if _is_empty_value(value):
                return f'缺少{key}'
            return f'{key}为{phrase}查询'

    phrases: list[str] = []
    for key, value in sorted(meaningful.items(), key=lambda x: _normalize_key(x[0])):
        if _normalize_key(key) in _SEARCH_KEYS:
            continue
        if _is_empty_value(value):
            phrases.append(f'缺少{key}')
            continue
        phrase = _value_phrase(key, value)
        if phrase:
            phrases.append(f'{key}{phrase}')

    if not phrases:
        return '条件查询' if action in {'列表', '搜索', '查询'} else '业务参数请求'

    joined = '、'.join(phrases[:3])
    if len(phrases) > 3:
        joined += '等'
    if action in {'列表', '搜索', '查询'}:
        return f'按{joined}筛选查询'
    return joined


def build_case_title(
    *,
    url: str,
    method: str = 'POST',
    request_params: Any = None,
) -> str:
    """规则生成自然中文标题（LLM 不可用时的兜底）。"""
    params = _merge_request_params(url, request_params)
    resource, action = _resource_action_label(url, method)
    intent = _intent_from_params(params, action=action)

    if action in {'列表', '搜索', '查询'}:
        title = f'{resource}{action}{intent}'
    elif action in {'创建', '新增', '更新', '删除', '详情', '导出', '导入', '保存', '提交', '登录', '注册', '批量'}:
        if intent in {'默认参数', '业务参数请求'}:
            title = f'{resource}{action}'
        else:
            title = f'{resource}{action}-{intent}'
    else:
        title = f'{resource}{action}{intent}'

    title = re.sub(r'\s+', '', title)
    title = title.replace('--', '-').strip('-')
    if len(title) > _TITLE_MAX:
        title = title[: _TITLE_MAX - 1] + '…'
    return title


def _parse_title_llm_payload(raw: str, count: int) -> list[str]:
    text = (raw or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s*```$', '', text)
    data = json.loads(text.strip())
    titles = [''] * count
    rows = data.get('titles') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get('index'))
        except (TypeError, ValueError):
            continue
        if 0 <= idx < count:
            titles[idx] = str(row.get('title') or '').strip()
    return titles


def _generate_titles_llm(
    cases: list[dict[str, Any]],
    *,
    model_name: str,
    api_key: str,
) -> list[str] | None:
    if not cases or not api_key:
        return None

    from langraph.interface.openai_client import get_openai_client
    from langraph.interface.prompts.interface_case_title_prompt import INTERFACE_CASE_TITLE_PROMPT

    payload = []
    for i, case in enumerate(cases):
        payload.append(
            {
                'index': i,
                'url': case.get('url'),
                'method': case.get('method'),
                'requestParams': case.get('requestParams') if case.get('requestParams') is not None else case.get('request_params'),
            }
        )

    client = get_openai_client(api_key=api_key)
    create_kwargs: dict[str, Any] = {
        'model': model_name,
        'messages': [
            {'role': 'system', 'content': INTERFACE_CASE_TITLE_PROMPT},
            {
                'role': 'user',
                'content': '请为下列用例生成 titles：\n' + json.dumps({'cases': payload}, ensure_ascii=False, indent=2),
            },
        ],
        'temperature': 0.2,
        'max_tokens': 2048,
    }
    try:
        try:
            completion = client.chat.completions.create(
                **create_kwargs,
                response_format={'type': 'json_object'},
            )
        except Exception as fmt_exc:
            logger.info('titles response_format 不可用，回退普通模式: %s', fmt_exc)
            completion = client.chat.completions.create(**create_kwargs)
        raw = (completion.choices[0].message.content or '').strip()
        if not raw:
            return None
        parsed = _parse_title_llm_payload(raw, len(cases))
        if not any(parsed):
            return None
        return parsed
    except Exception:
        logger.exception('用例标题 LLM 生成失败')
        return None


def _dedupe_titles(titles: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for title in titles:
        base = (title or '未命名用例').strip() or '未命名用例'
        count = seen.get(base, 0) + 1
        seen[base] = count
        if count > 1:
            suffix = f'（{count}）'
            trimmed = base[: _TITLE_MAX - len(suffix)]
            out.append(f'{trimmed}{suffix}')
        else:
            out.append(base[:_TITLE_MAX])
    return out


def ensure_distinct_case_titles(
    cases: list[dict[str, Any]],
    *,
    model_name: str | None = None,
    api_key: str | None = None,
) -> None:
    """就地重写 cases 的 title。"""
    if not cases:
        return

    titles: list[str] | None = None
    if model_name and api_key:
        titles = _generate_titles_llm(cases, model_name=model_name, api_key=api_key)

    if not titles:
        titles = [
            build_case_title(
                url=str(case.get('url') or ''),
                method=str(case.get('method') or 'POST'),
                request_params=case.get('requestParams') if case.get('requestParams') is not None else case.get('request_params'),
            )
            for case in cases
        ]
    else:
        fallback_titles = [
            build_case_title(
                url=str(case.get('url') or ''),
                method=str(case.get('method') or 'POST'),
                request_params=case.get('requestParams') if case.get('requestParams') is not None else case.get('request_params'),
            )
            for case in cases
        ]
        titles = [
            (titles[i] if i < len(titles) and titles[i] else fallback_titles[i])
            for i in range(len(cases))
        ]

    for case, title in zip(cases, _dedupe_titles(titles)):
        old = (case.get('title') or '').strip()
        new = (title or '').strip()
        if old and not is_broken_case_title(old):
            if is_broken_case_title(new) or len(new) < len(old):
                case['title'] = old[:_TITLE_MAX]
                continue
        case['title'] = new[:_TITLE_MAX]


def replace_case_json_block(text: str, cases: list[dict[str, Any]]) -> str:
    if not CASE_JSON_BLOCK_RE.search(text or ''):
        payload = {'cases': cases}
        block = '```case-json\n' + json.dumps(payload, ensure_ascii=False, indent=2) + '\n```'
        return f'{text.rstrip()}\n\n{block}' if (text or '').strip() else block

    payload = {'cases': cases}

    def repl(_: re.Match[str]) -> str:
        return '```case-json\n' + json.dumps(payload, ensure_ascii=False, indent=2) + '\n```'

    return CASE_JSON_BLOCK_RE.sub(repl, text, count=1)


def normalize_reply_case_titles(
    reply: str,
    *,
    model_name: str | None = None,
    api_key: str | None = None,
    skip_auto_titles: bool = False,
    forced_title: str | None = None,
    user_message: str = '',
) -> str:
    from .case_edit_intent import reconcile_case_title

    data = extract_case_json_block(reply)
    if not data or not isinstance(data.get('cases'), list):
        return reply
    cases = [dict(c) for c in data['cases'] if isinstance(c, dict)]
    if not cases:
        return reply
    if not skip_auto_titles:
        ensure_distinct_case_titles(cases, model_name=model_name, api_key=api_key)
    else:
        for case in cases:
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
    if forced_title:
        cases[0]['title'] = forced_title[:_TITLE_MAX]
    for case in cases:
        reconcile_case_title(
            case,
            user_message=user_message,
            reply=reply,
            forced_title=forced_title,
        )
    return replace_case_json_block(reply, cases)
