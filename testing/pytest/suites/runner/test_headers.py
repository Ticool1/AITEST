# -*- coding: utf-8 -*-
from runner.db import parse_pre_case_refs
from runner.headers import auth_placeholders_remain_in_headers, build_project_headers


def test_parse_pre_case_refs_multiple():
    assert parse_pre_case_refs("12, 15") == ["12", "15"]
    assert parse_pre_case_refs("") == []


def test_build_project_headers_token_placeholder():
    raw = '{"authorization": "Bearer {{token}}", "X-App": "ok"}'
    headers = build_project_headers(raw, token="abc123")
    assert headers["authorization"] == "Bearer abc123"
    assert headers["X-App"] == "ok"


def test_build_project_headers_bearer_token_without_space():
    raw = '{"authorization": "Bearer{{token}}"}'
    headers = build_project_headers(raw, token="eyJ.test")
    assert headers["authorization"] == "Bearer eyJ.test"


def test_fix_glued_bearer_jwt_after_replace():
    raw = '{"authorization": "BearereyJhbGci"}'
    headers = build_project_headers(raw, token="")
    # 无 token 时不改动非占位符值；直接测 replace 后粘连修复需经 apply 路径
    from runner.headers import _fix_glued_bearer_jwt

    assert _fix_glued_bearer_jwt("BearereyJxxx") == "Bearer eyJxxx"


def test_build_project_headers_cookie_placeholder():
    raw = '{"Cookie": "{{cookie}}"}'
    headers = build_project_headers(raw, cookie="sid=xyz")
    assert headers["Cookie"] == "sid=xyz"


def test_auth_placeholders_remain_in_headers():
    unresolved = build_project_headers('{"authorization": "Bearer{{token}}"}', token="")
    assert auth_placeholders_remain_in_headers(unresolved)
    resolved = build_project_headers('{"authorization": "Bearer{{token}}"}', token="eyJ")
    assert not auth_placeholders_remain_in_headers(resolved)


def test_build_project_headers_custom_auth_var():
    raw = '{"authorization": "Bearer {{access_token}}", "X-Code": "{{code}}"}'
    headers = build_project_headers(
        raw,
        token="ignored",
        auth_vars={"access_token": "eyJ.custom", "code": "200"},
    )
    assert headers["authorization"] == "Bearer eyJ.custom"
    assert headers["X-Code"] == "200"


def test_build_project_headers_custom_var_and_legacy_token():
    raw = '{"authorization": "Bearer {{token}}", "X-User": "{{user_id}}"}'
    headers = build_project_headers(
        raw,
        token="main-token",
        auth_vars={"user_id": "u1", "token": "from-vars"},
    )
    assert headers["authorization"] == "Bearer main-token"
    assert headers["X-User"] == "u1"


def test_overlay_headers_case_insensitive_override():
    from runner.headers import overlay_headers

    merged = overlay_headers(
        {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "Cookie": "a=1"},
        {"content-type": "multipart/form-data"},
    )
    keys = [k.lower() for k in merged]
    assert keys.count("content-type") == 1
    assert merged["content-type"] == "multipart/form-data"
    assert merged["Cookie"] == "a=1"


def test_overlay_headers_collapses_duplicate_extra_keys():
    from runner.headers import overlay_headers

    merged = overlay_headers(
        {},
        {"Content-Type": "application/json", "content-type": "text/plain"},
    )
    assert list(merged.keys()) == ["content-type"]
    assert merged["content-type"] == "text/plain"


def test_headers_need_auth_placeholder_custom_var():
    from runner.headers import headers_need_auth_placeholder

    assert headers_need_auth_placeholder('{"a": "{{merchant_id}}"}')
    assert not headers_need_auth_placeholder('{"a": "plain"}')
