"""接口用例 JSON 结构与 AI 输出解析（与执行引擎 YAML 字段对齐）。"""
from __future__ import annotations

import json
import re
from typing import Any

from runner.body_type import DEFAULT_BODY_TYPE, normalize_body_type, normalize_request_body
from .case_identity import filter_rows_by_case_identity
from .headers_kv import normalize_headers_input

CASE_JSON_BLOCK_RE = re.compile(r'```(?:case-json|json)\s*([\s\S]*?)```', re.IGNORECASE)

_CASE_ITEM_KNOWN_KEYS = frozenset({
    'title', 'url', 'method', 'bodyType', 'body_type',
    'requestParams', 'request_params',
    'responseAssert', 'response_assert',
    'responseSummary', 'response_summary',
    'probeError', 'probe_error',
    'extractData', 'extract_data',
    'preCase', 'pre_case',
    'skipped', 'waitSeconds', 'wait_seconds',
    'caseId', 'case_id',
})


def _request_params_is_empty(value: Any) -> bool:
    if value is None or value == '':
        return True
    if isinstance(value, str):
        stripped = value.strip()
        return not stripped or stripped == '{}'
    if isinstance(value, dict):
        return not value
    return False


def normalize_case_item_shape(item: dict[str, Any]) -> dict[str, Any]:
    """模型常把业务字段与 title/url 平级；归并到 requestParams。"""
    out = dict(item)
    loose: dict[str, Any] = {}
    for key in list(out.keys()):
        if key in _CASE_ITEM_KNOWN_KEYS:
            continue
        loose[key] = out.pop(key)
    if not loose:
        return out
    existing = out.get('requestParams', out.get('request_params'))
    if _request_params_is_empty(existing):
        out['requestParams'] = loose
    elif isinstance(existing, dict):
        out['requestParams'] = {**existing, **loose}
    else:
        out['requestParams'] = loose
    out.pop('request_params', None)
    return out


def _close_json_brackets(raw: str) -> str:
    in_string = False
    escape = False
    stack: list[str] = []
    for ch in raw:
        if in_string:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch in '{[':
            stack.append(ch)
        elif ch == '}' and stack and stack[-1] == '{':
            stack.pop()
        elif ch == ']' and stack and stack[-1] == '[':
            stack.pop()
    suffix = ''.join('}' if ch == '{' else ']' for ch in reversed(stack))
    return raw + suffix


def _repair_truncated_cases_json(raw: str) -> str | None:
    candidates: list[str] = []
    for marker in ('"templateContent"', '"content"'):
        idx = raw.find(marker)
        if idx > 0:
            cut = raw[:idx].rstrip().rstrip(',')
            candidates.append(_close_json_brackets(cut))
    candidates.append(_close_json_brackets(raw))
    for candidate in candidates:
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            continue
    return None


def _parse_cases_json_payload(raw: str) -> Any | None:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        repaired = _repair_truncated_cases_json(raw)
        if not repaired:
            return None
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            return None


def _normalize_cases_block(data: Any) -> dict[str, Any] | None:
    if isinstance(data, dict) and isinstance(data.get('cases'), list):
        cases = [
            normalize_case_item_shape(dict(c))
            for c in data['cases']
            if isinstance(c, dict)
        ]
        return {'cases': cases}
    if isinstance(data, list):
        cases = [normalize_case_item_shape(dict(c)) for c in data if isinstance(c, dict)]
        return {'cases': cases}
    return None


def _extract_balanced_json_object(text: str, start: int) -> str:
    """从 start 处的 `{` 起截取完整 JSON 对象，避免尾部说明文字导致解析失败。"""
    if start < 0 or start >= len(text) or text[start] != '{':
        return ''
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == '\\':
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return text[start:].strip()


def extract_case_json_block(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    match = CASE_JSON_BLOCK_RE.search(text)
    raw = match.group(1).strip() if match else ''
    if not raw:
        start = text.find('{"cases"')
        if start < 0:
            start = text.find('{')
        if start >= 0:
            raw = _extract_balanced_json_object(text, start) or text[start:].strip()
    if not raw:
        return None
    data = _parse_cases_json_payload(raw)
    if data is None:
        return None
    return _normalize_cases_block(data)


def strip_case_json_from_reply(text: str) -> str:
    """问答轮次若模型误输出 case-json，去掉代码块仅保留自然语言。"""
    if not text:
        return ''
    cleaned = CASE_JSON_BLOCK_RE.sub('', text).strip()
    return re.sub(r'\n{3,}', '\n\n', cleaned).strip()


def _as_json_text(value: Any, default: str) -> str:
    if value is None or value == '':
        return default
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        try:
            parsed = json.loads(stripped)
            return json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            return stripped
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def stable_json_text(value: str | None) -> str:
    """键序无关的稳定 JSON 字符串，便于断言等内容对比。"""
    if not value or not str(value).strip():
        return '{}'
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return str(value).strip()

    def sort_obj(obj: Any) -> Any:
        if isinstance(obj, list):
            return [sort_obj(x) for x in obj]
        if isinstance(obj, dict):
            return {k: sort_obj(obj[k]) for k in sorted(obj.keys())}
        return obj

    return json.dumps(sort_obj(parsed), ensure_ascii=False, separators=(',', ':'))


def pick_case_row_for_batch_save(
    *,
    case_pk: int | None,
    project_name: str,
    system_name: str,
    norm: dict[str, str | bool | int],
    conversation_id: int | None,
    get_by_id,
    model,
) -> Any | None:
    """解析批量保存应更新的库内行，避免同标题/URL 重复时 update_or_create 抛 MultipleObjectsReturned。"""
    if case_pk:
        return get_by_id(case_pk)

    qs = model.objects.filter(
        project_name=project_name,
        system_name=system_name,
        url=norm['url'],
        method=norm['method'],
    )
    if conversation_id:
        qs = qs.filter(conversation_id=conversation_id)

    title_rows = list(qs.filter(title=norm['title']).order_by('-id'))
    identity_matches = filter_rows_by_case_identity(title_rows, norm)
    if len(identity_matches) == 1:
        return identity_matches[0]
    if len(identity_matches) > 1:
        target = stable_json_text(str(norm['response_assert']))
        for row in identity_matches:
            if stable_json_text(row.response_assert) == target:
                return row
        return identity_matches[0]
    return None


def normalize_case_item(raw: dict[str, Any]) -> dict[str, str | bool | int]:
    title = (raw.get('title') or '').strip()
    if not title:
        raise ValueError('缺少用例标题')
    url = (raw.get('url') or '').strip()
    if not url:
        raise ValueError(f'用例「{title}」缺少请求路径')
    if url.startswith('http://') or url.startswith('https://'):
        from urllib.parse import urlparse

        parsed = urlparse(url)
        url = parsed.path or '/'
        if parsed.query:
            url = f'{url}?{parsed.query}'
    if not url.startswith('/'):
        url = '/' + url.lstrip('/')
    method = (raw.get('method') or 'POST').strip().upper()
    if method not in {'GET', 'POST', 'PUT', 'PATCH', 'DELETE'}:
        raise ValueError(f'用例「{title}」请求方法无效: {method}')
    body_type = normalize_body_type(raw.get('bodyType') or raw.get('body_type'))
    return {
        'title': title[:256],
        'url': url,
        'method': method,
        'body_type': body_type,
        'request_params': normalize_request_body(
            body_type,
            raw.get('requestParams') or raw.get('request_params'),
            title=title,
        ),
        'case_request_headers': normalize_headers_input(
            raw.get('caseRequestHeaders') or raw.get('case_request_headers')
        ),
        'response_assert': _as_json_text(raw.get('responseAssert') or raw.get('response_assert'), '{}'),
        'extract_data': (raw.get('extractData') or raw.get('extract_data') or '').strip(),
        'pre_case': (raw.get('preCase') or raw.get('pre_case') or '').strip(),
        'pre_sql': (raw.get('preSql') or raw.get('pre_sql') or '').strip(),
        'post_sql': (raw.get('postSql') or raw.get('post_sql') or '').strip(),
        'skipped': bool(raw.get('skipped', False)),
        'wait_seconds': max(0, int(raw.get('waitSeconds') or raw.get('wait_seconds') or 0)),
    }
