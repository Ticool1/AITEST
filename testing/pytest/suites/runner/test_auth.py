# -*- coding: utf-8 -*-
from runner.auth.resolver import effective_auth_type
from runner.auth.types import AUTH_JSON_TOKEN, AUTH_NONE, AUTH_WMS_SSO
from runner.auth.wms_sso import _app_session_ready
from runner.db import InterfaceProject
from runner.headers import build_project_headers


def _project(**kwargs):
    base = dict(
        id=1,
        user_id=1,
        name="demo",
        system_name="api",
        domain="https://example.com",
        auth_type="auto",
        auth_config=None,
        request_headers='{"Cookie": "{{cookie}}"}',
        token_login_url=None,
        token_login_method="POST",
        token_login_params=None,
        token_extract_jsonpath=None,
        status="active",
    )
    base.update(kwargs)
    return InterfaceProject(**base)


def test_effective_auth_type_auto_json_token():
    p = _project(token_login_url="https://x/login", token_extract_jsonpath="data.t")
    assert effective_auth_type(p) == AUTH_JSON_TOKEN


def test_effective_auth_type_explicit_wms():
    p = _project(auth_type="wms_sso")
    assert effective_auth_type(p) == AUTH_WMS_SSO


def test_effective_auth_type_none():
    p = _project(auth_type="none")
    assert effective_auth_type(p) == AUTH_NONE


def test_build_project_headers_cookie_placeholder():
    raw = '{"Cookie": "{{cookie}}", "X": "1"}'
    headers = build_project_headers(raw, cookie="a=1; b=2")
    assert headers["Cookie"] == "a=1; b=2"
    assert headers["X"] == "1"


def test_wms_normalize_vericode():
    from runner.auth.wms_sso import _normalize_vericode

    assert _normalize_vericode("  Ab3G ") == "ab3g"
    assert _normalize_vericode("12-34") == "1234"


def test_wms_fatal_login_error_detection():
    from runner.auth.wms_sso import _format_fatal_login_error, _is_fatal_login_error

    assert _is_fatal_login_error("员工编码不正确")
    msg = _format_fatal_login_error(
        "员工编码不正确",
        username="test",
        employee_code="test",
        employee_code_from_default=True,
    )
    assert "员工标识" in msg
    assert "username" in msg


def test_wms_app_session_requires_ims_cookie():
    from unittest.mock import MagicMock

    def _session(cookies):
        s = MagicMock()
        s.cookies.get_dict.return_value = cookies
        return s

    assert not _app_session_ready(_session({"K3REG_JSESSIONID": "x"}))
    assert _app_session_ready(_session({"K3IMS_JSESSIONID": "x"}))
    assert _app_session_ready(_session({"kingkooSoTicket": "x"}))
