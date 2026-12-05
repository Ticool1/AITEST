# -*- coding: utf-8 -*-
"""JSON Token 多步登录流（auth_config.login_flow）。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import requests

from common.assertion import ResponseAssertion
from common.http_client import apply_no_ssl_verify
from runner.auth.secrets import resolve_secret_value
from runner.auth.types import AuthResult
from runner.body_type import (
    BODY_TYPE_JSON,
    apply_body_type_headers,
    build_requests_kwargs,
    normalize_body_type,
)
from runner.db import InterfaceProject
from runner.expressions import (
    extract_from_response,
    parse_json_field,
    process_expressions,
    replace_placeholders,
)

MAX_LOGIN_STEPS = 5
LOGIN_FLOW_VERSION = 1


def _parse_auth_config_raw(project: InterfaceProject) -> dict[str, Any]:
    raw = getattr(project, "auth_config", None)
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _legacy_step_from_project(project: InterfaceProject) -> dict[str, Any] | None:
    url = (project.token_login_url or "").strip()
    extract = (project.token_extract_jsonpath or "").strip()
    if not url or not extract:
        return None
    method = (project.token_login_method or "POST").strip().upper()
    params = parse_json_field(project.token_login_params, default={})
    body_type = BODY_TYPE_JSON if method != "GET" else "none"
    if method == "GET":
        params = params if isinstance(params, dict) else {}
    return {
        "name": "登录",
        "url": url,
        "method": method,
        "body_type": body_type,
        "params": params if params is not None else {},
        "extract": {"token": extract.lstrip("$.")},
    }


def resolve_login_flow(project: InterfaceProject) -> dict[str, Any] | None:
    """解析项目 login_flow；无多步配置时从 legacy 字段合成单步。"""
    cfg = _parse_auth_config_raw(project)
    flow = cfg.get("login_flow")
    if isinstance(flow, dict):
        steps = flow.get("steps")
        if isinstance(steps, list) and steps:
            normalized = _normalize_flow(flow)
            if normalized:
                return normalized
    legacy = _legacy_step_from_project(project)
    if not legacy:
        return None
    return {
        "version": LOGIN_FLOW_VERSION,
        "steps": [legacy],
        "output": {"token": "token"},
        "share_session": True,
    }


def _normalize_flow(flow: dict[str, Any]) -> dict[str, Any] | None:
    steps_in = flow.get("steps")
    if not isinstance(steps_in, list) or not steps_in:
        return None
    steps: list[dict[str, Any]] = []
    for idx, raw in enumerate(steps_in[:MAX_LOGIN_STEPS]):
        if not isinstance(raw, dict):
            continue
        step = _normalize_step(raw, idx + 1)
        if step:
            steps.append(step)
    if not steps:
        return None
    output = flow.get("output") if isinstance(flow.get("output"), dict) else {}
    token_var = str(output.get("token") or "token").strip() or "token"
    share = flow.get("share_session")
    return {
        "version": LOGIN_FLOW_VERSION,
        "steps": steps,
        "output": {"token": token_var},
        "share_session": True if share is None else bool(share),
    }


def _normalize_step(raw: dict[str, Any], index: int) -> dict[str, Any] | None:
    url = str(raw.get("url") or "").strip()
    if not url:
        return None
    method = str(raw.get("method") or "POST").strip().upper()
    body_type = normalize_body_type(raw.get("body_type") or raw.get("bodyType"))
    if method == "GET":
        body_type = "none"
    params = raw.get("params")
    if params is None:
        params = raw.get("request_params") or raw.get("requestParams") or {}
    params = parse_json_field(params, default={})
    extract_raw = raw.get("extract")
    extract: dict[str, str] = {}
    if isinstance(extract_raw, dict):
        for k, v in extract_raw.items():
            key = str(k).strip()
            path = str(v or "").strip().lstrip("$.")
            if key and path:
                extract[key] = path
    headers_raw = raw.get("headers")
    headers: dict[str, str] = {}
    if isinstance(headers_raw, dict):
        headers = {str(k): "" if v is None else str(v) for k, v in headers_raw.items() if str(k).strip()}
    assert_raw = raw.get("assert")
    assert_rules: dict[str, Any] = {}
    if isinstance(assert_raw, dict):
        assert_rules = assert_raw
    name = str(raw.get("name") or f"步骤{index}").strip() or f"步骤{index}"
    return {
        "name": name,
        "url": url,
        "method": method,
        "body_type": body_type,
        "params": params if params is not None else {},
        "headers": headers,
        "extract": extract,
        "assert": assert_rules,
    }


def _build_step_url(project: InterfaceProject, url: str) -> str:
    text = (url or "").strip()
    if text.startswith("http://") or text.startswith("https://"):
        return text
    domain = (project.domain or "").strip().rstrip("/")
    if not domain:
        raise ValueError(f"步骤 URL「{text}」为相对路径，请先在项目管理中配置域名")
    if not domain.startswith(("http://", "https://")):
        domain = f"https://{domain}"
    if not text.startswith("/"):
        text = f"/{text}"
    return f"{domain}{text}"


def _resolve_env_refs(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _resolve_env_refs(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_env_refs(v) for v in value]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("${env:") and stripped.endswith("}"):
            return resolve_secret_value(stripped)
        if stripped.startswith("env:"):
            return resolve_secret_value(stripped)
    return value


def _prepare_step_payload(step: dict[str, Any], context: dict[str, Any]) -> tuple[Any, dict[str, str]]:
    params = step.get("params")
    params = process_expressions(params)
    params = _resolve_env_refs(params)
    params = replace_placeholders(params, context, preserve_type=False)
    headers = dict(step.get("headers") or {})
    headers = process_expressions(headers)
    headers = _resolve_env_refs(headers)
    headers = replace_placeholders(headers, context, preserve_type=False)
    return params, headers


def _extract_to_context(resp_json: Any, extract: dict[str, str], context: dict[str, Any]) -> dict[str, Any]:
    extracted: dict[str, Any] = {}
    for var, path in (extract or {}).items():
        rule = f"{var}: {path}"
        part = extract_from_response(resp_json, rule, context)
        extracted.update(part)
    return extracted


def _check_step_assert(resp_json: Any, rules: dict[str, Any]) -> str | None:
    if not rules:
        return None
    for key, expected in rules.items():
        assertion = ResponseAssertion({"json": resp_json if isinstance(resp_json, dict) else {}})
        actual = assertion.get_json_value(str(key).lstrip("$."))
        if actual != expected:
            return f"断言失败：{key} 期望 {expected!r}，实际 {actual!r}"
    return None


def _mask_token(value: str) -> str:
    text = (value or "").strip()
    if len(text) <= 8:
        return "***"
    return f"{text[:4]}...{text[-4:]}"


def run_login_flow(
    project: InterfaceProject,
    *,
    timeout: int = 20,
    cache_result: bool = True,
) -> AuthResult:
    flow = resolve_login_flow(project)
    if not flow:
        return AuthResult(error="未配置 Token 登录 URL 或 login_flow")

    steps: list[dict[str, Any]] = flow["steps"]
    output_token_var = str(flow.get("output", {}).get("token") or "token").strip() or "token"
    share_session = bool(flow.get("share_session", True))

    context: dict[str, Any] = {}
    step_logs: list[dict[str, Any]] = []
    session = requests.Session()
    apply_no_ssl_verify(session)

    for idx, step in enumerate(steps, start=1):
        step_name = step.get("name") or f"步骤{idx}"
        try:
            full_url = _build_step_url(project, str(step.get("url") or ""))
            method = str(step.get("method") or "GET").upper()
            body_type = normalize_body_type(step.get("body_type"))
            params, extra_headers = _prepare_step_payload(step, context)
            headers = {"Accept": "application/json", **extra_headers}
            apply_body_type_headers(headers, body_type)
            req_kwargs = build_requests_kwargs(method, body_type, params)

            http = session if share_session else requests.Session()
            if not share_session:
                apply_no_ssl_verify(http)
            if method == "GET":
                resp = http.get(
                    full_url,
                    params=req_kwargs.get("params"),
                    headers=headers,
                    timeout=timeout,
                )
            else:
                resp = http.request(method, full_url, headers=headers, timeout=timeout, **req_kwargs)

            try:
                payload = resp.json() if resp.content else {}
            except Exception:
                payload = {"raw": (resp.text or "")[:2000]}

            log_item = {
                "index": idx,
                "name": step_name,
                "method": method,
                "url": full_url,
                "status_code": resp.status_code,
                "extracted": {},
                "ok": resp.status_code < 400,
            }

            if resp.status_code >= 400:
                log_item["error"] = f"HTTP {resp.status_code}: {(resp.text or '')[:500]}"
                return AuthResult(
                    error=f"鉴权第 {idx} 步「{step_name}」失败：{log_item['error']}",
                    extra={"steps": step_logs + [log_item], "cache_result": cache_result},
                )

            assert_err = _check_step_assert(payload, step.get("assert") or {})
            if assert_err:
                log_item["ok"] = False
                log_item["error"] = assert_err
                return AuthResult(
                    error=f"鉴权第 {idx} 步「{step_name}」{assert_err}",
                    extra={"steps": step_logs + [log_item], "cache_result": cache_result},
                )

            extracted = _extract_to_context(payload, step.get("extract") or {}, context)
            log_item["extracted"] = {
                k: (_mask_token(str(v)) if k.lower() in {"token", "access_token"} else v)
                for k, v in extracted.items()
            }
            step_logs.append(log_item)

            if not share_session and http is not session:
                http.close()
        except ValueError as exc:
            return AuthResult(
                error=f"鉴权第 {idx} 步「{step_name}」参数错误：{exc}",
                extra={"steps": step_logs, "cache_result": cache_result},
            )
        except requests.RequestException as exc:
            return AuthResult(
                error=f"鉴权第 {idx} 步「{step_name}」请求异常：{exc}",
                extra={"steps": step_logs, "cache_result": cache_result},
            )

    token = str(context.get(output_token_var) or "").strip()
    if not token:
        return AuthResult(
            error=f"登录流完成但未从变量「{output_token_var}」取得 Token，请检查最后一步 extract 与 output 配置",
            extra={"steps": step_logs, "cache_result": cache_result},
        )

    auth_vars = {
        str(k): str(v)
        for k, v in context.items()
        if v is not None and str(v).strip()
    }

    return AuthResult(
        token=token,
        extra={
            "steps": step_logs,
            "token_var": output_token_var,
            "auth_vars": auth_vars,
            "cache_result": cache_result,
        },
    )


def build_login_flow_auth_config(
    steps: list[dict[str, Any]],
    *,
    output_token: str = "token",
    share_session: bool = True,
    merge_base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构建写入 auth_config 的 login_flow 段（保留 stdapi 等其它键）。"""
    base = dict(merge_base or {})
    base["version"] = LOGIN_FLOW_VERSION
    base["login_flow"] = {
        "steps": steps[:MAX_LOGIN_STEPS],
        "output": {"token": output_token or "token"},
        "share_session": bool(share_session),
    }
    return base
