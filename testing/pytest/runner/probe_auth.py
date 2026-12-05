# -*- coding: utf-8 -*-
"""探针与用例执行：鉴权失效判定（401 / SSO 登录页）。"""
from __future__ import annotations

_SSO_LOGIN_MARKERS = (
    '神州金库',
    '/reg/sso/loginSubmit',
    'login_usercode',
    'sso-login',
)


def is_sso_login_page(text: str) -> bool:
    """WMS 等系统会话失效时常返回 200 + SSO 登录页 HTML，而非 401。"""
    sample = (text or '')[:12000]
    if not sample:
        return False
    lower = sample.lower()
    if '<!doctype html' not in lower and '<html' not in lower:
        return False
    return any(marker in sample for marker in _SSO_LOGIN_MARKERS)


def auth_response_failed(status_code: int, response_text: str) -> bool:
    return status_code == 401 or is_sso_login_page(response_text)
