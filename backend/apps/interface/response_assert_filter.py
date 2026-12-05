"""按探针响应摘要 / 真实 body 剔除 responseAssert 中无法对应的键。"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_SUMMARY_META_KEYS = frozenset(
    {
        'status',
        'probe_error',
        'response_preview',
        'truncated',
        'body',
        'body_len',
        'body_item_keys',
        'body_type',
    }
)


def _path_exists_in_body(body: Any, path: str) -> bool:
    """路径在响应体中存在（含值为 null 的键）。"""
    normalized = (path or '').strip().lstrip('$.').replace('[', '.').replace(']', '')
    parts = [p.strip() for p in normalized.split('.') if p.strip()]
    if not parts:
        return False
    cur: Any = body
    for part in parts:
        if isinstance(cur, dict):
            if part not in cur:
                return False
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if not (0 <= idx < len(cur)):
                return False
            cur = cur[idx]
        else:
            return False
    return True


def _is_summary_literal_key(key: str) -> bool:
    if key in _SUMMARY_META_KEYS:
        return False
    if key.endswith('_len') or key.endswith('_keys') or key.endswith('_item_keys'):
        return False
    if key.endswith('_type'):
        return False
    return True


def _path_allowed_by_summary(path: str, summary: dict[str, Any] | None) -> bool:
    sm = summary if isinstance(summary, dict) else {}
    if not sm or sm.get('probe_error'):
        return False

    normalized = (path or '').strip().replace('[', '.').replace(']', '')
    parts = [p for p in normalized.split('.') if p]
    if not parts:
        return False

    if len(parts) == 1:
        key = parts[0]
        if key in sm and _is_summary_literal_key(key):
            return True
        if f'{key}_len' in sm or f'{key}_keys' in sm:
            return True
        return False

    dotted_prefixes = ['.'.join(parts[: i + 1]) for i in range(len(parts))]
    for prefix in dotted_prefixes:
        if f'{prefix}_len' in sm or f'{prefix}_keys' in sm or f'{prefix}_item_keys' in sm:
            return True

    if parts[0] == 'data' and len(parts) >= 2:
        sub = parts[1].split('[')[0]
        data_keys = sm.get('data_keys')
        if isinstance(data_keys, list) and sub in data_keys:
            return True

    return False


def _body_usable_for_paths(body: Any) -> bool:
    return isinstance(body, (dict, list))


def filter_response_assert_to_evidence(
    ra: dict[str, Any] | None,
    *,
    summary: dict[str, Any] | None = None,
    body: Any = None,
) -> dict[str, Any]:
    """保留能在真实 body 或响应摘要中找到依据的断言键；`contains` 始终保留。"""
    if not isinstance(ra, dict) or not ra:
        return {}

    use_body = _body_usable_for_paths(body)
    out: dict[str, Any] = {}
    dropped: list[str] = []

    for key, value in ra.items():
        if key == 'contains':
            if value is not None and str(value).strip():
                out[key] = value
            continue

        allowed = False
        if use_body:
            allowed = _path_exists_in_body(body, key)
        else:
            allowed = _path_allowed_by_summary(key, summary)

        if allowed:
            out[key] = value
        else:
            dropped.append(key)

    if dropped:
        logger.info('responseAssert 剔除无响应依据的键: %s', ', '.join(dropped))
    return out
