# -*- coding: utf-8 -*-
from runner.body_type import (
    BODY_TYPE_FORM_DATA,
    BODY_TYPE_FORM_URLENCODED,
    BODY_TYPE_JSON,
    BODY_TYPE_NONE,
    apply_body_type_headers,
    body_type_from_content_type,
    build_requests_kwargs,
    resolve_effective_body_type,
)


def test_apply_body_type_headers_none_strips_project_content_type():
    headers = {
        "authorization": "Bearer x",
        "Content-Type": "application/json",
    }
    apply_body_type_headers(headers, BODY_TYPE_NONE)
    assert "Content-Type" not in headers
    assert "content-type" not in {k.lower() for k in headers}
    assert headers["authorization"] == "Bearer x"


def test_apply_body_type_headers_json_keeps_existing_content_type():
    headers = {"Content-Type": "application/json; charset=UTF-8"}
    apply_body_type_headers(headers, BODY_TYPE_JSON)
    assert headers["Content-Type"] == "application/json; charset=UTF-8"


def test_apply_body_type_headers_form_data_strips_project_content_type():
    headers = {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}
    apply_body_type_headers(headers, BODY_TYPE_FORM_DATA)
    assert not any(k.lower() == "content-type" for k in headers)


def test_body_type_from_content_type():
    assert body_type_from_content_type(
        "application/x-www-form-urlencoded;charset=UTF-8"
    ) == BODY_TYPE_FORM_URLENCODED
    assert body_type_from_content_type(
        "multipart/form-data; boundary=----WebKitFormBoundaryX"
    ) == BODY_TYPE_FORM_DATA
    assert body_type_from_content_type("application/json") == BODY_TYPE_JSON


def test_resolve_effective_body_type_case_content_type_wins():
    headers = {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}
    extra = {"content-type": "multipart/form-data"}
    assert (
        resolve_effective_body_type(BODY_TYPE_JSON, headers, extra) == BODY_TYPE_FORM_DATA
    )


def test_resolve_effective_body_type_project_urlencoded_when_json_body():
    headers = {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}
    assert (
        resolve_effective_body_type(BODY_TYPE_JSON, headers, {})
        == BODY_TYPE_FORM_URLENCODED
    )


def test_build_requests_kwargs_delete_none_has_no_body():
    kwargs = build_requests_kwargs("DELETE", BODY_TYPE_NONE, None)
    assert kwargs == {}
