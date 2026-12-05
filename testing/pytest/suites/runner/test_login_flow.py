# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch

import pytest

from runner.auth.login_flow import (
    MAX_LOGIN_STEPS,
    build_login_flow_auth_config,
    resolve_login_flow,
    run_login_flow,
)
from runner.db import InterfaceProject


def _project(**kwargs):
    base = dict(
        id=1,
        user_id=1,
        name="demo",
        system_name="api",
        domain="https://example.com",
        auth_type="json_token",
        auth_config=None,
        request_headers="{}",
        token_login_url=None,
        token_login_method="POST",
        token_login_params=None,
        token_extract_jsonpath=None,
        status="active",
    )
    base.update(kwargs)
    return InterfaceProject(**base)


def test_resolve_login_flow_from_legacy_fields():
    p = _project(
        token_login_url="https://example.com/login",
        token_extract_jsonpath="data.token",
        token_login_params='{"u":"a"}',
    )
    flow = resolve_login_flow(p)
    assert flow is not None
    assert len(flow["steps"]) == 1
    assert flow["steps"][0]["url"] == "https://example.com/login"
    assert flow["steps"][0]["extract"]["token"] == "data.token"


def test_resolve_login_flow_from_auth_config():
    p = _project(
        auth_config='{"login_flow":{"steps":[{"url":"/login","method":"POST","body_type":"json","params":{"a":1},"extract":{"token":"data.t"}}],"output":{"token":"token"}}}',
    )
    flow = resolve_login_flow(p)
    assert flow is not None
    assert len(flow["steps"]) == 1
    assert flow["steps"][0]["url"] == "/login"


def test_build_login_flow_auth_config_preserves_stdapi():
    cfg = build_login_flow_auth_config(
        [{"url": "/login", "method": "POST", "extract": {"token": "data.token"}}],
        merge_base={"stdapi": {"appKey": "k"}},
    )
    assert cfg["stdapi"]["appKey"] == "k"
    assert len(cfg["login_flow"]["steps"]) == 1


def test_run_login_flow_success():
    p = _project(
        token_login_url="https://example.com/login",
        token_extract_jsonpath="data.token",
        token_login_params="{}",
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"data":{"token":"abc123xyz"}}'
    mock_resp.text = mock_resp.content.decode()
    mock_resp.json.return_value = {"data": {"token": "abc123xyz"}}

    with patch("runner.auth.login_flow.requests.Session") as session_cls:
        session = session_cls.return_value
        session.request.return_value = mock_resp
        result = run_login_flow(p, cache_result=False)

    assert result.ok
    assert result.token == "abc123xyz"
    assert len(result.extra.get("steps") or []) == 1


def test_run_login_flow_multi_step_with_context():
    p = _project(
        auth_config='{"login_flow":{"steps":[{"name":"s1","url":"https://example.com/a","method":"POST","body_type":"json","params":{},"extract":{"code":"data.code"}},{"name":"s2","url":"https://example.com/b","method":"POST","body_type":"json","params":{"code":"${code}"},"extract":{"token":"data.token"}}],"output":{"token":"token"}}}',
    )
    r1 = MagicMock()
    r1.status_code = 200
    r1.content = b'{"data":{"code":"C001"}}'
    r1.text = r1.content.decode()
    r1.json.return_value = {"data": {"code": "C001"}}
    r2 = MagicMock()
    r2.status_code = 200
    r2.content = b'{"data":{"token":"final-token"}}'
    r2.text = r2.content.decode()
    r2.json.return_value = {"data": {"token": "final-token"}}

    with patch("runner.auth.login_flow.requests.Session") as session_cls:
        session = session_cls.return_value
        session.request.side_effect = [r1, r2]
        result = run_login_flow(p, cache_result=False)

    assert result.ok
    assert result.token == "final-token"
    assert len(result.extra["steps"]) == 2
    assert session.request.call_count == 2
    second_call_kwargs = session.request.call_args_list[1].kwargs
    assert second_call_kwargs["json"]["code"] == "C001"


def test_max_login_steps_cap():
    steps = [{"url": f"/s{i}", "method": "GET", "extract": {"token": "data.t"}} for i in range(8)]
    cfg = build_login_flow_auth_config(steps)
    assert len(cfg["login_flow"]["steps"]) == MAX_LOGIN_STEPS
