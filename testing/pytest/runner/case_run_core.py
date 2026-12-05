# -*- coding: utf-8 -*-
"""单条平台库用例的 HTTP、变量提取和断言。"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from runner.body_type import (
    BODY_TYPE_FORM_DATA,
    BODY_TYPE_FORM_URLENCODED,
    BODY_TYPE_TEXT,
    apply_body_type_headers,
    normalize_body_type,
    resolve_effective_body_type,
)
from runner.wms_stdapi_sign import build_http_extra_with_stdapi_sign, parse_stdapi_gateway_config
from runner.case_sql import run_case_sql
from runner.headers import auth_placeholders_remain_in_headers
from runner.probe_auth import auth_response_failed

from runner.case_assert import run_response_assertions
from runner.db import InterfaceTestCase
from runner.expressions import (
    extract_from_response,
    is_missing,
    parse_json_field,
    process_expressions,
    replace_placeholders,
)
from runner.project_session import ProjectSession, normalize_url_path
from runner.sanitize import response_preview


@dataclass
class CaseRunResult:
    method: str
    full_url: str
    req_json: Any
    request_headers: Dict[str, Any]
    status_code: int
    resp_json: Any
    resp_text: str
    duration_ms: int
    body_preview: str
    body_len: int
    extracted: Dict[str, Any] = field(default_factory=dict)
    assert_passed: bool = False
    assert_details: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def http_ok(self) -> bool:
        return self.status_code == 200


def _merge_case_request_headers(
    session: ProjectSession,
    case: InterfaceTestCase,
) -> Dict[str, Any]:
    return dict(session.build_request_headers_for_case(case))


def _parse_request_body(
    case: InterfaceTestCase, session: ProjectSession, body_type: str | None = None
) -> Any:
    body_type = normalize_body_type(
        body_type if body_type is not None else getattr(case, "body_type", None)
    )
    raw = case.request_params
    if body_type == BODY_TYPE_TEXT:
        body = '' if raw is None else str(raw)
        body = process_expressions(body)
        return replace_placeholders(body, session.context, preserve_type=False)

    body = parse_json_field(raw, default=None)
    if isinstance(body, str):
        body = parse_json_field(body, default={})
    if body is not None:
        body = process_expressions(body)
        preserve = normalize_body_type(body_type) not in (
            BODY_TYPE_FORM_URLENCODED,
            BODY_TYPE_FORM_DATA,
        )
        body = replace_placeholders(body, session.context, preserve_type=preserve)
    return body


def _prepare_case_request(
    case: InterfaceTestCase,
    session: ProjectSession,
) -> Tuple[str, str, Any, Dict[str, Any], str, Dict[str, Any]]:
    url = normalize_url_path(case.url)
    url = process_expressions(url)
    url = replace_placeholders(url, session.context, preserve_type=False)

    body_type = normalize_body_type(getattr(case, "body_type", None))
    extra = parse_json_field(getattr(case, "case_request_headers", None), default={}) or {}
    if not isinstance(extra, dict):
        extra = {}
    req_headers = _merge_case_request_headers(session, case)
    effective_bt = resolve_effective_body_type(body_type, req_headers, extra)
    apply_body_type_headers(req_headers, effective_bt)
    req_body = _parse_request_body(case, session, effective_bt)

    method = (case.method or "GET").upper()
    full_url = session.client._build_url(url)
    kwargs = build_http_extra_with_stdapi_sign(
        full_url,
        method,
        effective_bt,
        req_body,
        req_headers,
        stdapi_gateway_config=parse_stdapi_gateway_config(
            getattr(session.project, "auth_config", None)
        ),
    )
    session.client.session.headers.clear()
    session.client.session.headers.update(req_headers)
    return method, url, req_body, req_headers, full_url, kwargs


def _guard_resolved_auth_headers(session: ProjectSession) -> None:
    """发请求前拦截未替换的鉴权占位符，避免静默 401。"""
    headers = {str(k): str(v) for k, v in session.client.session.headers.items()}
    if auth_placeholders_remain_in_headers(headers):
        raise RuntimeError(
            "项目请求头中的鉴权占位符未替换；"
            "请重启执行引擎，并在项目管理中确认 Token 登录与请求头配置"
        )


def _send_case_request(
    session: ProjectSession,
    method: str,
    url: str,
    kwargs: Dict[str, Any],
) -> Tuple[Any, int]:
    _guard_resolved_auth_headers(session)
    t0 = time.time()
    raw = session.client.request(method, url, return_response=True, **kwargs)
    duration_ms = int((time.time() - t0) * 1000)
    return raw, duration_ms


def run_platform_case_core(
    case: InterfaceTestCase,
    session: ProjectSession,
) -> CaseRunResult:
    """准备参数、发请求、提取变量、执行断言（成功时写入 session.context）。"""
    session.ensure_auth()

    if case.pre_sql:
        run_case_sql(case.pre_sql, label=f"前置SQL [用例 {case.id}]", project=session.project)

    pre_case_raw = (getattr(case, "pre_case", None) or "").strip()
    if pre_case_raw and case.wait_seconds and int(case.wait_seconds) > 0:
        time.sleep(int(case.wait_seconds))

    method, url, req_json, req_headers, full_url, kwargs = _prepare_case_request(
        case, session
    )
    raw, duration_ms = _send_case_request(session, method, url, kwargs)
    session.refresh_cookie_from_jar()

    resp_text = raw.text or ""
    retry_on_auth = os.environ.get(
        "PLATFORM_AUTH_RETRY_ON_FAILURE", "true"
    ).strip().lower() in {"1", "true", "yes", "on"}
    if (
        retry_on_auth
        and session._needs_auth()
        and auth_response_failed(raw.status_code, resp_text)
    ):
        session.invalidate_auth_cache()
        session.ensure_auth(force_refresh=True)
        method, url, req_json, req_headers, full_url, kwargs = _prepare_case_request(
            case, session
        )
        raw, duration_ms = _send_case_request(session, method, url, kwargs)
        session.refresh_cookie_from_jar()
        resp_text = raw.text or ""

    try:
        resp_json = raw.json() if raw.content else {}
    except Exception:
        resp_json = {}

    preview, body_len = response_preview(resp_json, resp_text)

    extracted: Dict[str, Any] = {}
    assert_passed = False
    assert_details: List[Dict[str, Any]] = []

    if raw.status_code == 200:
        if case.extract_data and not is_missing(case.extract_data):
            extracted = extract_from_response(
                resp_json, case.extract_data, session.context
            )
        assert_passed, assert_details = run_response_assertions(
            case.response_assert, resp_json, resp_text, session.context
        )

    if case.post_sql:
        run_case_sql(case.post_sql, label=f"后置SQL [用例 {case.id}]", project=session.project)

    if case.wait_seconds and int(case.wait_seconds) > 0 and not pre_case_raw:
        time.sleep(int(case.wait_seconds))

    return CaseRunResult(
        method=method,
        full_url=full_url,
        req_json=req_json,
        request_headers=req_headers,
        status_code=raw.status_code,
        resp_json=resp_json,
        resp_text=resp_text,
        duration_ms=duration_ms,
        body_preview=preview,
        body_len=body_len,
        extracted=extracted,
        assert_passed=assert_passed,
        assert_details=assert_details,
    )
