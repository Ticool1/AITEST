# -*- coding: utf-8 -*-
"""项目 request_headers 解析与鉴权占位符替换（{{token}}、{{cookie}}、自定义 extract 变量）。"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Mapping, Optional

from runner.expressions import parse_json_field

_TOKEN_PATTERN = re.compile(r"\{\{token\}\}|\$\{token\}|\{\{TOKEN\}\}", re.I)
_COOKIE_PATTERN = re.compile(r"\{\{cookie\}\}|\$\{cookie\}|\{\{COOKIE\}\}", re.I)
_AUTH_VAR_PATTERN = re.compile(
    r"\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}|\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}"
)
_BEARER_AUTH_VAR_PREFIX_RE = re.compile(
    r"Bearer\s*(\{\{[a-zA-Z_][a-zA-Z0-9_]*\}\}|\$\{[a-zA-Z_][a-zA-Z0-9_]*\})",
    re.I,
)


def _normalize_auth_placeholder_text(text: str) -> str:
    return _BEARER_AUTH_VAR_PREFIX_RE.sub(r"Bearer \1", text or "")


def _fix_glued_bearer_jwt(text: str) -> str:
    if not text:
        return text
    return re.sub(r"^Bearer(?=eyJ)", "Bearer ", text, flags=re.I)


def _normalize_auth_vars(auth_vars: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    if not auth_vars:
        return {}
    out: Dict[str, str] = {}
    for key, val in auth_vars.items():
        name = str(key).strip()
        if not name or val is None:
            continue
        text = str(val).strip()
        if text:
            out[name] = text
    return out


def _replace_custom_auth_vars(text: str, auth_vars: Dict[str, str]) -> str:
    if not auth_vars:
        return text

    def repl(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2) or ""
        if name.lower() in {"token", "cookie"}:
            return match.group(0)
        val = auth_vars.get(name)
        if val is not None and str(val).strip():
            return str(val)
        return match.group(0)

    return _AUTH_VAR_PATTERN.sub(repl, text)


def replace_auth_placeholders_in_value(
    value: Any,
    *,
    token: str = "",
    cookie: str = "",
    auth_vars: Optional[Mapping[str, Any]] = None,
) -> Any:
    vars_map = _normalize_auth_vars(auth_vars)
    if isinstance(value, str):
        out = _normalize_auth_placeholder_text(value)
        if token:
            out = _TOKEN_PATTERN.sub(token, out)
        if cookie:
            out = _COOKIE_PATTERN.sub(cookie, out)
        out = _replace_custom_auth_vars(out, vars_map)
        return _fix_glued_bearer_jwt(out)
    if isinstance(value, dict):
        return {
            k: replace_auth_placeholders_in_value(
                v, token=token, cookie=cookie, auth_vars=vars_map
            )
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            replace_auth_placeholders_in_value(
                v, token=token, cookie=cookie, auth_vars=vars_map
            )
            for v in value
        ]
    return value


def replace_token_in_value(value: Any, token: str) -> Any:
    return replace_auth_placeholders_in_value(value, token=token)


def overlay_headers(
    base: Optional[Dict[str, str]],
    extra: Optional[Mapping[str, Any]],
) -> Dict[str, str]:
    """合并请求头：extra 同名键（忽略大小写）覆盖 base，避免 Content-Type 与 content-type 并存。"""
    out: Dict[str, str] = {}
    for key, val in (base or {}).items():
        name = str(key).strip()
        if name:
            out[name] = "" if val is None else str(val)
    collapsed: Dict[str, str] = {}
    for key, val in (extra or {}).items():
        name = str(key).strip()
        if not name:
            continue
        for existing in list(collapsed.keys()):
            if existing.lower() == name.lower():
                del collapsed[existing]
        collapsed[name] = "" if val is None else str(val)
    for name, val in collapsed.items():
        for existing in list(out.keys()):
            if existing.lower() == name.lower():
                del out[existing]
        out[name] = val
    return out


def header_value_ci(headers: Optional[Mapping[str, Any]], name: str) -> str:
    target = (name or "").lower()
    if not target or not headers:
        return ""
    for key, val in headers.items():
        if str(key).lower() == target:
            return "" if val is None else str(val)
    return ""


def build_project_headers(
    request_headers_raw: Optional[str],
    token: Optional[str] = None,
    cookie: Optional[str] = None,
    auth_vars: Optional[Mapping[str, Any]] = None,
) -> Dict[str, str]:
    """
    公共请求头仅来自项目表 JSON；替换鉴权占位符。
    支持 {{token}} / {{cookie}} 及登录 extract 中的自定义变量（如 {{access_token}}）。
    """
    headers = parse_json_field(request_headers_raw, default={}) or {}
    if not isinstance(headers, dict):
        return {}
    token_val = (token or "").strip()
    cookie_val = (cookie or "").strip()
    vars_map = _normalize_auth_vars(auth_vars)
    if not token_val and not cookie_val and not vars_map:
        return {str(k): str(v) for k, v in headers.items()}
    resolved = replace_auth_placeholders_in_value(
        copy.deepcopy(headers),
        token=token_val,
        cookie=cookie_val,
        auth_vars=vars_map,
    )
    return {str(k): str(v) for k, v in resolved.items()}


def headers_need_auth_placeholder(request_headers_raw: Optional[str]) -> bool:
    text = str(request_headers_raw or "")
    return bool(_AUTH_VAR_PATTERN.search(text))


def auth_placeholders_remain_in_headers(headers: Dict[str, str]) -> bool:
    """请求头值中是否仍含未替换的鉴权占位符。"""
    for value in headers.values():
        if _AUTH_VAR_PATTERN.search(str(value or "")):
            return True
    return False
