# -*- coding: utf-8 -*-
"""按项目 auth_type 解析鉴权结果。"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from runner.auth.cache import get_cached_auth, invalidate_cached_auth, set_cached_auth
from runner.auth.login_flow import resolve_login_flow, run_login_flow
from runner.auth.types import (
    AUTH_AUTO,
    AUTH_JSON_TOKEN,
    AUTH_NONE,
    AUTH_WMS_SSO,
    AuthResult,
)
from runner.auth.wms_sso import fetch_wms_sso_cookie

if TYPE_CHECKING:
    from runner.db import InterfaceProject

logger = logging.getLogger(__name__)


def effective_auth_type(project: "InterfaceProject") -> str:
    raw = (getattr(project, "auth_type", None) or "").strip().lower()
    if raw in (AUTH_NONE, AUTH_JSON_TOKEN, AUTH_WMS_SSO):
        return raw
    if raw == AUTH_AUTO or not raw:
        if (project.token_login_url or "").strip() or resolve_login_flow(project):
            return AUTH_JSON_TOKEN
        return AUTH_NONE
    return AUTH_JSON_TOKEN


def _from_cache_payload(payload: dict) -> AuthResult:
    extra: dict = {}
    auth_vars = payload.get("auth_vars")
    if isinstance(auth_vars, dict):
        extra["auth_vars"] = {
            str(k): str(v) for k, v in auth_vars.items() if v is not None and str(v).strip()
        }
    return AuthResult(
        token=str(payload.get("token") or "").strip(),
        cookie=str(payload.get("cookie") or "").strip(),
        from_cache=True,
        extra=extra,
    )


def _to_cache_payload(result: AuthResult) -> dict:
    payload: dict = {"token": result.token, "cookie": result.cookie}
    auth_vars = result.extra.get("auth_vars")
    if isinstance(auth_vars, dict) and auth_vars:
        payload["auth_vars"] = auth_vars
    return payload


def resolve_project_auth(
    project: "InterfaceProject",
    *,
    force_refresh: bool = False,
    timeout: int = 20,
    dry_run: bool = False,
) -> AuthResult:
    auth_type = effective_auth_type(project)
    if auth_type == AUTH_NONE:
        return AuthResult()

    project_id = int(getattr(project, "id", 0) or 0)
    if project_id and not force_refresh and not dry_run:
        cached = get_cached_auth(project_id)
        if cached and (cached.get("token") or cached.get("cookie")):
            logger.info("使用鉴权缓存 project_id=%s type=%s", project_id, auth_type)
            return _from_cache_payload(cached)

    if auth_type == AUTH_JSON_TOKEN:
        if not resolve_login_flow(project):
            return AuthResult(error="未配置 Token 登录 URL 或 login_flow")
        result = run_login_flow(project, timeout=timeout, cache_result=not dry_run)
        if result.ok and project_id and not dry_run:
            set_cached_auth(project_id, _to_cache_payload(result))
        return result
    if auth_type == AUTH_WMS_SSO:
        result = fetch_wms_sso_cookie(
            domain=project.domain,
            auth_config=getattr(project, "auth_config", None),
            timeout=timeout,
        )
    else:
        return AuthResult(error=f"不支持的鉴权类型: {auth_type}")

    if result.ok and project_id:
        set_cached_auth(project_id, _to_cache_payload(result))
    return result


def invalidate_project_auth(project_id: int) -> None:
    if project_id:
        invalidate_cached_auth(project_id)
