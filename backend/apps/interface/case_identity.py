"""用例唯一性：同 URL/方法下按标题、请求头、传参区分，避免误覆盖。"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qsl

from runner.body_type import BODY_TYPE_FORM_URLENCODED, BODY_TYPE_TEXT, normalize_body_type

# 会话 Cookie、浏览器噪声等不参与「是否同一条用例」判断
_IDENTITY_HEADER_EXCLUDE = frozenset({
    'cookie',
    'authorization',
    'accept',
    'accept-language',
    'user-agent',
    'referer',
    'origin',
    'priority',
    'sec-ch-ua',
    'sec-ch-ua-mobile',
    'sec-ch-ua-platform',
    'sec-fetch-dest',
    'sec-fetch-mode',
    'sec-fetch-site',
    'x-requested-with',
})


def is_stdapi_case_url(url: str) -> bool:
    return '/stdapi' in (url or '').lower()


def headers_dict_from_raw(headers_raw: Any) -> dict[str, str]:
    if not headers_raw:
        return {}
    if isinstance(headers_raw, dict):
        data = headers_raw
    else:
        try:
            parsed = json.loads(str(headers_raw).strip() or '{}')
        except json.JSONDecodeError:
            return {}
        data = parsed if isinstance(parsed, dict) else {}
    out: dict[str, str] = {}
    for key, val in data.items():
        k = str(key).strip()
        if not k:
            continue
        out[k] = '' if val is None else str(val)
    return out


def identity_headers_from_probe(headers: dict[str, str] | None) -> dict[str, str]:
    """从 cURL 提取参与用例身份区分的请求头（排除 Cookie 等易变/浏览器头）。"""
    if not headers:
        return {}
    out: dict[str, str] = {}
    for key, val in headers.items():
        if str(key).lower() in _IDENTITY_HEADER_EXCLUDE:
            continue
        text = str(val or '').strip()
        if text:
            out[key] = text
    return out


def headers_identity_fingerprint(headers_raw: Any) -> str:
    headers = headers_dict_from_raw(headers_raw)
    filtered = {
        k: headers[k]
        for k in sorted(headers)
        if k.lower() not in _IDENTITY_HEADER_EXCLUDE
    }
    if not filtered:
        return ''
    return json.dumps(filtered, ensure_ascii=False, separators=(',', ':'))


def request_params_identity_fingerprint(params_raw: Any, body_type: str = 'json') -> str:
    from .case_schema import stable_json_text

    bt = normalize_body_type(body_type)
    if params_raw is None:
        return ''
    if isinstance(params_raw, (dict, list)):
        text = json.dumps(params_raw, ensure_ascii=False)
    else:
        text = str(params_raw).strip()
    if not text or text == '{}':
        return ''

    if bt == BODY_TYPE_TEXT:
        return text

    if bt == BODY_TYPE_FORM_URLENCODED:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                ordered = {k: parsed[k] for k in sorted(parsed)}
                return json.dumps(ordered, ensure_ascii=False, separators=(',', ':'))
        except json.JSONDecodeError:
            pass
        pairs = parse_qsl(text, keep_blank_values=True)
        if pairs:
            ordered = {k: v for k, v in sorted(pairs)}
            return json.dumps(ordered, ensure_ascii=False, separators=(',', ':'))
        return text

    return stable_json_text(text)


def stdapi_gateway_method_from_headers(headers_raw: Any) -> str:
    """从 case_request_headers 读取 WMS 网关 method（如 CreatePO）。"""
    for key, val in headers_dict_from_raw(headers_raw).items():
        if key.lower() == 'method' and str(val).strip():
            return str(val).strip()
    return ''


def case_draft_identity_key(
    *,
    method: str,
    url: str,
    title: str,
    case_request_headers: Any = None,
    request_params: Any = None,
    body_type: str = 'json',
) -> str:
    m = (method or 'GET').strip().upper()
    u = (url or '').strip()
    t = (title or '').strip()
    parts = [m, u, t]
    hdr = headers_identity_fingerprint(case_request_headers)
    if hdr:
        parts.append(f'h:{hdr}')
    params = request_params_identity_fingerprint(request_params, body_type)
    if params:
        parts.append(f'p:{params}')
    return '|'.join(parts)


def _identity_payload_from_mapping(data: dict[str, Any]) -> dict[str, str]:
    return {
        'method': (data.get('method') or 'GET').strip().upper(),
        'url': (data.get('url') or '').strip(),
        'title': (data.get('title') or '').strip(),
        'headers_fp': headers_identity_fingerprint(
            data.get('case_request_headers') or data.get('caseRequestHeaders'),
        ),
        'params_fp': request_params_identity_fingerprint(
            data.get('request_params') or data.get('requestParams'),
            str(data.get('body_type') or data.get('bodyType') or 'json'),
        ),
    }


def _identity_payload_from_row(row: Any) -> dict[str, str]:
    return {
        'method': (getattr(row, 'method', None) or 'GET').strip().upper(),
        'url': (getattr(row, 'url', None) or '').strip(),
        'title': (getattr(row, 'title', None) or '').strip(),
        'headers_fp': headers_identity_fingerprint(getattr(row, 'case_request_headers', None)),
        'params_fp': request_params_identity_fingerprint(
            getattr(row, 'request_params', None),
            getattr(row, 'body_type', None) or 'json',
        ),
    }


def cases_have_same_identity(norm: dict[str, Any], row: Any) -> bool:
    left = _identity_payload_from_mapping(norm)
    right = _identity_payload_from_row(row)
    return left == right


def filter_rows_by_case_identity(rows: list[Any], norm: dict[str, Any]) -> list[Any]:
    return [row for row in rows if cases_have_same_identity(norm, row)]


# 兼容旧引用
def filter_rows_by_stdapi_gateway_method(rows: list[Any], gateway_method: str) -> list[Any]:
    gw = (gateway_method or '').strip()
    if not gw:
        return []
    return [
        row
        for row in rows
        if stdapi_gateway_method_from_headers(getattr(row, 'case_request_headers', None)) == gw
    ]
