# -*- coding: utf-8 -*-
"""auth_config 敏感字段支持环境变量引用，避免明文落库。"""
from __future__ import annotations

import os
import re
from typing import Any

_ENV_REF_RE = re.compile(r'^\$\{env:([A-Za-z_][A-Za-z0-9_]*)\}$')
_ENV_REF_SHORT_RE = re.compile(r'^env:([A-Za-z_][A-Za-z0-9_]*)$')

_SENSITIVE_KEYS = frozenset({
    'password',
    'secret',
    'api_key',
    'apikey',
    'client_secret',
})


def _is_sensitive_key(key: str) -> bool:
    lower = (key or '').strip().lower()
    if lower in _SENSITIVE_KEYS:
        return True
    return 'password' in lower or 'secret' in lower


def resolve_secret_value(value: Any, *, field_name: str = '') -> Any:
    """将 `${env:VAR}` 或 `env:VAR` 解析为环境变量值。"""
    if not isinstance(value, str):
        return value
    text = value.strip()
    match = _ENV_REF_RE.match(text) or _ENV_REF_SHORT_RE.match(text)
    if not match:
        return value
    var_name = match.group(1)
    resolved = (os.environ.get(var_name) or '').strip()
    if not resolved:
        label = field_name or var_name
        raise ValueError(f'鉴权配置字段「{label}」引用的环境变量 {var_name} 未设置')
    return resolved


def resolve_auth_config_secrets(cfg: dict[str, Any]) -> dict[str, Any]:
    """递归解析 auth_config 中的环境变量引用。"""
    out: dict[str, Any] = {}
    for key, value in cfg.items():
        if isinstance(value, dict):
            out[key] = resolve_auth_config_secrets(value)
        elif _is_sensitive_key(str(key)):
            out[key] = resolve_secret_value(value, field_name=str(key))
        else:
            out[key] = value
    return out
