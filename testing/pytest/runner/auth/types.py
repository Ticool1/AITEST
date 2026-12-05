# -*- coding: utf-8 -*-
"""项目鉴权类型与结果。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

AUTH_NONE = "none"
AUTH_JSON_TOKEN = "json_token"
AUTH_WMS_SSO = "wms_sso"
AUTH_AUTO = "auto"

AUTH_TYPES = frozenset({AUTH_NONE, AUTH_JSON_TOKEN, AUTH_WMS_SSO})


@dataclass
class AuthResult:
    token: str = ""
    cookie: str = ""
    error: str = ""
    from_cache: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.token or self.cookie)
