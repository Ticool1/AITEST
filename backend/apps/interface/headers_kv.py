"""请求头键值对与 JSON 文本互转（项目管理 / 用例级请求头共用）。"""
from __future__ import annotations

import json
from typing import Any

from .headers_parse import parse_request_headers


def overlay_headers(base: dict[str, str] | None, extra: dict[str, Any] | None) -> dict[str, str]:
    """合并请求头：extra 同名键（忽略大小写）覆盖 base，避免 Content-Type 与 content-type 并存。"""
    out: dict[str, str] = {}
    for key, val in (base or {}).items():
        name = str(key).strip()
        if name:
            out[name] = '' if val is None else str(val)
    collapsed: dict[str, str] = {}
    for key, val in (extra or {}).items():
        name = str(key).strip()
        if not name:
            continue
        for existing in list(collapsed.keys()):
            if existing.lower() == name.lower():
                del collapsed[existing]
        collapsed[name] = '' if val is None else str(val)
    for name, val in collapsed.items():
        for existing in list(out.keys()):
            if existing.lower() == name.lower():
                del out[existing]
        out[name] = val
    return out


def headers_dict_to_json(headers: dict[str, str]) -> str:
    cleaned = overlay_headers({}, headers)
    return json.dumps(cleaned, ensure_ascii=False)


def parse_headers_kv(raw: str) -> dict[str, str]:
    text = (raw or '').strip()
    if not text:
        return {}
    return parse_request_headers(text)


def normalize_headers_input(raw: Any) -> str:
    """API 入参：JSON 字符串或 dict → 规范化 JSON 文本。"""
    if raw is None:
        return '{}'
    if isinstance(raw, dict):
        return headers_dict_to_json(raw)
    if isinstance(raw, list):
        merged: dict[str, str] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            key = str(item.get('key') or item.get('name') or '').strip()
            if not key:
                continue
            merged = overlay_headers(merged, {key: str(item.get('value') or '')})
        return headers_dict_to_json(merged)
    text = str(raw).strip()
    if not text:
        return '{}'
    return headers_dict_to_json(parse_headers_kv(text))
