# -*- coding: utf-8 -*-
from dataclasses import dataclass
from unittest.mock import MagicMock, patch

import pytest

from runner.case_run_core import run_platform_case_core
from runner.db import InterfaceTestCase
from runner.project_session import ProjectSession
from lib.runner_samples import sample_case as _case
from lib.runner_samples import sample_project as _project


def test_run_platform_case_core_http_and_assert():
    session = ProjectSession(_project())
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"code": 0}'
    mock_resp.text = '{"code": 0}'
    mock_resp.json.return_value = {"code": 0}

    with patch.object(session.client, "request", return_value=mock_resp):
        result = run_platform_case_core(_case(), session)

    assert result.http_ok
    assert result.assert_passed
    assert result.body_preview == '{"code": 0}'
    assert result.full_url.endswith("/ping")


def test_run_platform_case_core_non_200_skips_assert():
    session = ProjectSession(_project())
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.content = b"error"
    mock_resp.text = "error"
    mock_resp.json.side_effect = ValueError("not json")

    with patch.object(session.client, "request", return_value=mock_resp):
        result = run_platform_case_core(_case(), session)

    assert not result.http_ok
    assert not result.assert_passed
    assert result.assert_details == []


def test_run_platform_case_core_post_form_uses_data_not_json():
    project = _project()
    project.request_headers = (
        '{"Cookie": "sid=1", "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}'
    )
    session = ProjectSession(project)
    case = InterfaceTestCase(
        id=2,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="wms-list",
        url="/k3_ims/order/do/fetchlist",
        method="POST",
        request_params='{"pageSize": 20, "createTimeBegin": "2026-06-08 00:00:00"}',
        response_assert='{"success": true}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"success": true, "total": 1, "data": []}'
    mock_resp.text = '{"success": true, "total": 1, "data": []}'
    mock_resp.json.return_value = {"success": True, "total": 1, "data": []}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        result = run_platform_case_core(case, session)

    assert result.assert_passed
    _, kwargs = mock_request.call_args
    assert "data" in kwargs
    assert "json" not in kwargs
    assert kwargs["data"]["pageSize"] == "20"


def test_run_platform_case_core_post_flat_json_defaults_to_json_body():
    """无 Content-Type 时扁平 POST 参数默认走 JSON，避免误发 form 导致 400。"""
    session = ProjectSession(_project())
    case = InterfaceTestCase(
        id=3,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="list",
        url="/api/list",
        method="POST",
        request_params='{"page": 1, "page_size": 20}',
        response_assert='{"code": 0}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"code": 0}'
    mock_resp.text = '{"code": 0}'
    mock_resp.json.return_value = {"code": 0}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        result = run_platform_case_core(case, session)

    assert result.assert_passed
    _, kwargs = mock_request.call_args
    assert "json" in kwargs
    assert "data" not in kwargs
    assert kwargs["json"]["page"] == 1


def test_case_request_headers_do_not_leak_between_cases():
    """580 的用例级请求头不应污染 581（如 stdapi method）。"""
    project = _project()
    project.request_headers = '{"Cookie": "sid=1"}'
    session = ProjectSession(project)
    session.client.session.headers.update(
        {"method": "AcceptOrder", "X-Only-580": "yes", "Cookie": "sid=1"}
    )
    case581 = InterfaceTestCase(
        id=581,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="fetch",
        url="/k3_ims/order/do/fetchlist",
        method="POST",
        body_type="form-urlencoded",
        request_params='{"preciseValue": "1"}',
        case_request_headers="{}",
        response_assert='{"total": 1}',
        extract_data=None,
        pre_case="580",
        skipped=False,
        wait_seconds=0,
    )
    headers = session.build_request_headers_for_case(case581)
    lowered = {str(k).lower() for k in headers}
    assert "method" not in lowered
    assert "X-Only-580" not in headers


def test_build_headers_merges_jar_cookies_after_predecessor():
    project = _project()
    project.request_headers = '{"Cookie": "K3IMS_JSESSIONID=login"}'
    session = ProjectSession(project)
    session._auth_cookie = "K3IMS_JSESSIONID=login"
    session.client.session.cookies.set(
        "K3IMS_JSESSIONID", "after-580", domain="example.com", path="/"
    )
    session.refresh_cookie_from_jar()
    case581 = InterfaceTestCase(
        id=581,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="fetch",
        url="/k3_ims/order/do/fetchlist",
        method="POST",
        body_type="form-urlencoded",
        request_params='{"preciseValue": "1"}',
        case_request_headers="{}",
        response_assert='{"total": 1}',
        extract_data=None,
        pre_case="580",
        skipped=False,
        wait_seconds=0,
    )
    headers = session.build_request_headers_for_case(case581)
    assert "K3IMS_JSESSIONID=after-580" in headers.get("Cookie", "")


def test_form_extract_variable_substituted_as_string():
    project = _project()
    project.request_headers = (
        '{"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}'
    )
    session = ProjectSession(project)
    session.context["preciseValue"] = 300000022332
    case = InterfaceTestCase(
        id=581,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="fetch",
        url="/k3_ims/order/do/fetchlist",
        method="POST",
        body_type="form-urlencoded",
        request_params=(
            '{"preciseValue": "${preciseValue}", "preciseType": "doId", '
            '"pageIndex": "0", "pageSize": "20"}'
        ),
        response_assert='{"total": 1}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"total": 1, "data": [{"doId": "300000022332"}]}'
    mock_resp.text = mock_resp.content.decode()
    mock_resp.json.return_value = {"total": 1, "data": [{"doId": "300000022332"}]}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        run_platform_case_core(case, session)

    _, kwargs = mock_request.call_args
    assert kwargs["data"]["preciseValue"] == "300000022332"
    assert isinstance(kwargs["data"]["preciseValue"], str)


def test_case_content_type_overrides_project_case_insensitive():
    project = _project()
    project.request_headers = (
        '{"Cookie": "sid=1", "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}'
    )
    session = ProjectSession(project)
    case = InterfaceTestCase(
        id=746,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="create",
        url="/k3_wms/rk/putaway/basicrece/sn/process/save",
        method="POST",
        body_type="json",
        request_params='{"jsonData": "{\\"tagCode\\":\\"\\"}"}',
        case_request_headers='{"content-type": "application/json"}',
        response_assert='{"success": true}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"success": true, "result": 1}'
    mock_resp.text = '{"success": true, "result": 1}'
    mock_resp.json.return_value = {"success": True, "result": 1}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        run_platform_case_core(case, session)

    sent = dict(session.client.session.headers)
    ct_keys = [k for k in sent if str(k).lower() == "content-type"]
    assert len(ct_keys) == 1
    assert "json" in str(sent[ct_keys[0]]).lower()
    _, kwargs = mock_request.call_args
    assert "json" in kwargs
    assert "data" not in kwargs
    assert "files" not in kwargs


def test_case_multipart_content_type_sends_form_data():
    project = _project()
    project.request_headers = (
        '{"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}'
    )
    session = ProjectSession(project)
    case = InterfaceTestCase(
        id=746,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="create",
        url="/k3_wms/rk/putaway/basicrece/sn/process/save",
        method="POST",
        body_type="json",
        request_params='{"jsonData": "{\\"tagCode\\":\\"\\"}"}',
        case_request_headers='{"content-type": "multipart/form-data"}',
        response_assert='{"success": true}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"success": true, "result": 1}'
    mock_resp.text = '{"success": true, "result": 1}'
    mock_resp.json.return_value = {"success": True, "result": 1}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        run_platform_case_core(case, session)

    sent = dict(session.client.session.headers)
    assert not any(str(k).lower() == "content-type" for k in sent)
    _, kwargs = mock_request.call_args
    assert "files" in kwargs
    assert "json" not in kwargs
    assert kwargs["files"]["jsonData"][1] == '{"tagCode":""}'


def test_explicit_form_data_body_type_strips_project_urlencoded():
    project = _project()
    project.request_headers = (
        '{"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}'
    )
    session = ProjectSession(project)
    case = InterfaceTestCase(
        id=746,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="create",
        url="/save",
        method="POST",
        body_type="form-data",
        request_params='{"jsonData": "x"}',
        case_request_headers="{}",
        response_assert='{"success": true}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"success": true}'
    mock_resp.text = '{"success": true}'
    mock_resp.json.return_value = {"success": True}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        run_platform_case_core(case, session)

    sent = dict(session.client.session.headers)
    assert not any(str(k).lower() == "content-type" for k in sent)
    _, kwargs = mock_request.call_args
    assert "files" in kwargs


def test_run_platform_case_core_delete_none_omits_content_type():
    """body_type=none 时不应带 Content-Type，避免对端解析空 JSON body。"""
    project = _project()
    project.request_headers = (
        '{"authorization": "Bearer t", "Content-Type": "application/json"}'
    )
    session = ProjectSession(project)
    case = InterfaceTestCase(
        id=497,
        user_id=1,
        project_name="demo",
        system_name="api",
        title="delete",
        url="/api/v1/customer/products/112",
        method="DELETE",
        body_type="none",
        request_params="",
        response_assert='{"code": 200}',
        extract_data=None,
        pre_case=None,
        skipped=False,
        wait_seconds=0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"code": 200, "msg": "success"}'
    mock_resp.text = '{"code": 200, "msg": "success"}'
    mock_resp.json.return_value = {"code": 200, "msg": "success"}

    with patch.object(session, "ensure_auth"), patch.object(
        session.client, "request", return_value=mock_resp
    ) as mock_request:
        result = run_platform_case_core(case, session)

    assert result.assert_passed
    _, kwargs = mock_request.call_args
    assert "json" not in kwargs
    assert "data" not in kwargs
    sent_headers = dict(session.client.session.headers)
    assert not any(k.lower() == "content-type" for k in sent_headers)


def test_run_platform_case_core_auth_retry_on_sso_login_page():
    project = _project()
    project.auth_type = "json_token"
    project.request_headers = '{"Cookie": "{{cookie}}"}'
    session = ProjectSession(project)
    session._auth_cookie = "sid=test"
    session._auth_applied = True

    login_html = (
        '<!DOCTYPE html><html><title>神州金库</title>'
        '<form action="/reg/sso/loginSubmit"></form>'
    )
    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.content = b'{"code": 0}'
    ok_resp.text = '{"code": 0}'
    ok_resp.json.return_value = {"code": 0}

    fail_resp = MagicMock()
    fail_resp.status_code = 200
    fail_resp.content = login_html.encode()
    fail_resp.text = login_html
    fail_resp.json.side_effect = ValueError("not json")

    invalidate_mock = MagicMock()
    request_mock = MagicMock(side_effect=[fail_resp, ok_resp])
    with patch.object(session, "ensure_auth"), patch.object(
        session, "invalidate_auth_cache", invalidate_mock
    ), patch.object(session.client, "request", request_mock):
        result = run_platform_case_core(_case(), session)

    assert invalidate_mock.called
    assert request_mock.call_count == 2
    assert result.http_ok
    assert result.assert_passed
