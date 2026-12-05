"""从本轮用户消息提取 cURL 请求头 / 域名，供探针优先使用。"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .headers_parse import parse_request_headers

_CURL_FLAG_RE = re.compile(r'(?:^|\s)(?:-H|--header)\s+', re.IGNORECASE)
_CURL_COOKIE_RE = re.compile(r'(?:^|\s)(?:-b|--cookie)\s+', re.IGNORECASE)
# 下一个 curl 参数（-H、--data、-X 等）
_CURL_NEXT_ARG_RE = re.compile(
    r'\s-(?:[A-Za-z]|data-raw|data-binary|data-urlencode|compressed|location|request|connect-timeout)\b|\s--[a-z]',
    re.IGNORECASE,
)

_INLINE_HEADERS_JSON_RE = re.compile(
    r'(?:requestHeaders|request_headers|headers)\s*[:：]\s*(\{[\s\S]*?\})',
    re.IGNORECASE,
)
_LABELED_HEADERS_JSON_RE = re.compile(
    r'请求头\s*[:：]\s*(\{[\s\S]*?\})',
    re.IGNORECASE,
)

_AUTH_HEADER_NAMES = frozenset({
    'authorization',
    'cookie',
    'x-api-key',
    'x-auth-token',
    'x-access-token',
    'token',
})


def _normalize_curl_text(text: str) -> str:
    """合并 curl 反斜杠换行。"""
    lines: list[str] = []
    buf: list[str] = []
    for line in (text or '').splitlines():
        stripped = line.rstrip()
        if stripped.endswith('\\'):
            buf.append(stripped[:-1].strip())
            continue
        buf.append(stripped)
        lines.append(' '.join(part for part in buf if part))
        buf = []
    if buf:
        lines.append(' '.join(part for part in buf if part))
    return '\n'.join(lines)


def _split_header_line(line: str) -> tuple[str, str] | None:
    line = (line or '').strip()
    if not line or ':' not in line:
        return None
    key, _, value = line.partition(':')
    key = key.strip()
    value = value.strip()
    if not key:
        return None
    return key, value


def _read_quoted_value(text: str, start: int, quote: str) -> tuple[str, int]:
    end = start + 1
    chars: list[str] = []
    while end < len(text):
        ch = text[end]
        if ch == '\\' and end + 1 < len(text):
            chars.append(text[end + 1])
            end += 2
            continue
        if ch == quote:
            return ''.join(chars), end + 1
        chars.append(ch)
        end += 1
    return ''.join(chars), end


def _extract_header_value(text: str, start: int) -> tuple[str, int]:
    if start >= len(text):
        return '', start
    ch = text[start]
    if ch in "'\"":
        raw, next_pos = _read_quoted_value(text, start, ch)
        return raw, next_pos
    nxt = _CURL_NEXT_ARG_RE.search(text, start)
    end = nxt.start() if nxt else len(text)
    return text[start:end].strip(), end


def _filter_nonempty_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        k: v
        for k, v in headers.items()
        if (k or '').strip() and str(v or '').strip()
    }


def _has_auth_header(headers: dict[str, str]) -> bool:
    return any(k.lower() in _AUTH_HEADER_NAMES for k in headers)


def merge_probe_headers(
    user_headers: dict[str, str] | None,
    project_headers: dict[str, str],
) -> dict[str, str]:
    """
    用户 cURL 请求头优先；若其中无鉴权头，则补项目管理里的鉴权头（不读历史对话）。
    """
    project_headers = _filter_nonempty_headers(project_headers)
    if user_headers is None:
        return dict(project_headers)

    merged = _filter_nonempty_headers(user_headers)
    if _has_auth_header(merged):
        return merged

    for key, value in project_headers.items():
        if key.lower() in _AUTH_HEADER_NAMES:
            merged.setdefault(key, value)
    return merged


def parse_curl_cookie(text: str) -> str:
    """解析 cURL 的 -b / --cookie，转为 Cookie 请求头值。"""
    normalized = _normalize_curl_text(text)
    if 'curl' not in normalized.lower():
        return ''

    flat = ' '.join(normalized.split())
    match = _CURL_COOKIE_RE.search(flat)
    if not match:
        return ''
    raw, _ = _extract_header_value(flat, match.end())
    return (raw or '').strip()


def parse_curl_headers(text: str) -> dict[str, str]:
    """解析 cURL 命令中的 -H / --header 与 -b / --cookie（支持带空格的无引号值）。"""
    normalized = _normalize_curl_text(text)
    if 'curl' not in normalized.lower():
        return {}

    flat = ' '.join(normalized.split())
    headers: dict[str, str] = {}
    pos = 0
    while True:
        match = _CURL_FLAG_RE.search(flat, pos)
        if not match:
            break
        raw, next_pos = _extract_header_value(flat, match.end())
        pair = _split_header_line(raw)
        if pair:
            headers[pair[0]] = pair[1]
        pos = max(next_pos, match.end() + 1)

    cookie = parse_curl_cookie(text)
    if cookie:
        headers.setdefault('Cookie', cookie)
    return headers


def extract_curl_origin(text: str) -> str | None:
    """从 cURL 中提取 scheme://host，供探针直连与 Apifox 一致的 API 域名。"""
    normalized = _normalize_curl_text(text)
    if 'curl' not in normalized.lower():
        return None

    flat = ' '.join(normalized.split())
    url_patterns = (
        re.compile(r"curl\s+(?:--location\s+)?(?:--request\s+\w+\s+|-X\s+\w+\s+)?'([^']+)'", re.I),
        re.compile(r'curl\s+(?:--location\s+)?(?:--request\s+\w+\s+|-X\s+\w+\s+)?"([^"]+)"', re.I),
        re.compile(r'curl\s+(?:--location\s+)?(?:--request\s+\w+\s+|-X\s+\w+\s+)?(https?://[^\s\'"]+)', re.I),
    )
    for pattern in url_patterns:
        match = pattern.search(flat)
        if not match:
            continue
        raw = (match.group(1) or '').strip()
        if not raw.startswith(('http://', 'https://')):
            continue
        parsed = urlparse(raw)
        if parsed.scheme and parsed.netloc:
            return f'{parsed.scheme}://{parsed.netloc}'
    return None


def _parse_json_headers_blob(raw: str) -> dict[str, str]:
    try:
        return parse_request_headers(raw)
    except ValueError:
        return {}


def parse_inline_json_headers(text: str) -> dict[str, str]:
    """解析消息中显式写出的 requestHeaders / 请求头 JSON。"""
    for pattern in (_INLINE_HEADERS_JSON_RE, _LABELED_HEADERS_JSON_RE):
        match = pattern.search(text or '')
        if not match:
            continue
        parsed = _parse_json_headers_blob(match.group(1))
        if parsed:
            return parsed
    return {}


def extract_user_message_headers(content: str) -> dict[str, str] | None:
    """
    从本轮用户输入提取请求头。

    - 有 cURL -H / 显式 headers JSON → 返回 dict
    - 无任何请求头信息 → 返回 None
    """
    text = (content or '').strip()
    if not text:
        return None

    headers = parse_curl_headers(text)
    if not headers:
        headers = parse_inline_json_headers(text)

    headers = _filter_nonempty_headers(headers)
    return headers if headers else None


def extract_user_probe_context(content: str) -> tuple[dict[str, str] | None, str | None]:
    """返回 (本轮请求头, cURL 中的 API origin)。"""
    return extract_user_message_headers(content), extract_curl_origin(content)


def extract_conversation_probe_context(conversation) -> tuple[dict[str, str] | None, str | None]:
    """从会话近期用户消息中回溯 cURL 请求头（改标题/改断言时本轮常无 cURL）。"""
    if conversation is None:
        return None, None
    messages = list(conversation.messages.filter(role='user').order_by('-id')[:20])
    for msg in messages:
        headers, origin = extract_user_probe_context(msg.content or '')
        if headers or origin:
            return headers, origin
    return None, None


def _url_path_needle(url: str) -> str:
    text = (url or '').strip()
    if not text:
        return ''
    if '://' in text:
        try:
            parsed = urlparse(text)
            path = parsed.path or '/'
            if parsed.query:
                return f'{path}?{parsed.query}'
            return path
        except ValueError:
            return text
    return text if text.startswith('/') else f'/{text.lstrip("/")}'


def extract_probe_headers_for_url(conversation, url: str) -> dict[str, str]:
    """按 URL 在会话用户消息中查找对应 cURL，提取身份相关请求头。"""
    from .case_identity import identity_headers_from_probe

    if conversation is None:
        return {}
    needle = _url_path_needle(url)
    if not needle:
        return {}
    messages = list(conversation.messages.filter(role='user').order_by('-id')[:40])
    for msg in messages:
        content = msg.content or ''
        if needle not in content and needle.replace('//', '/') not in content:
            continue
        headers, _ = extract_user_probe_context(content)
        if headers:
            return identity_headers_from_probe(headers)
    return {}
