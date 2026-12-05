# -*- coding: utf-8 -*-
"""平台 DB 用例执行会话：HttpClient、鉴权、跨用例变量 context。"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from common.http_client import HttpClient
from runner.auth import effective_auth_type, invalidate_project_auth, resolve_project_auth
from runner.auth.types import AUTH_WMS_SSO
from runner.cookie_sync import (
    cookie_header_from_session,
    merge_session_cookies_into_headers,
    seed_session_cookies,
)
from runner.db import InterfaceProject, InterfaceTestCase
from runner.expressions import parse_json_field
from runner.headers import (
    auth_placeholders_remain_in_headers,
    build_project_headers,
    headers_need_auth_placeholder,
    overlay_headers,
)
from runner.sanitize import mask_headers

DEFAULT_CASE_TIMEOUT = int(os.environ.get("PLATFORM_DEBUG_CASE_TIMEOUT_SEC", "60"))


def normalize_url_path(url: str) -> str:
    """绝对 URL 解析为 path+query，供与 domain 拼接。"""
    url = (url or "").strip()
    if url.startswith("http://") or url.startswith("https://"):
        parsed = urlparse(url)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        return path
    return url


class ProjectSession:
    """单项目组的 HttpClient、鉴权与变量 context。"""

    def __init__(self, project: InterfaceProject, case_timeout: int = DEFAULT_CASE_TIMEOUT):
        self.project = project
        self.context: Dict[str, Any] = {}
        self._auth_token: Optional[str] = None
        self._auth_cookie: Optional[str] = None
        self._auth_vars: Dict[str, str] = {}
        self._auth_applied = False
        headers = parse_json_field(project.request_headers, default={}) or {}
        if not isinstance(headers, dict):
            headers = {}
        # 含 {{token}}/{{cookie}} 的模板头必须在 ensure_auth 后注入，禁止原样挂到 Session
        initial_headers: Dict[str, str] = {}
        if not headers_need_auth_placeholder(project.request_headers):
            initial_headers = {str(k): str(v) for k, v in headers.items()}
        self.client = HttpClient(
            base_url=project.domain,
            timeout=case_timeout,
            default_headers=initial_headers,
        )

    def _needs_auth(self) -> bool:
        auth_type = effective_auth_type(self.project)
        if auth_type != "none":
            return True
        return headers_need_auth_placeholder(self.project.request_headers)

    def ensure_auth(self, *, force_refresh: bool = False) -> None:
        if self._auth_applied and not force_refresh and not self._needs_auth():
            return
        if not self._needs_auth():
            self._auth_applied = True
            return

        result = resolve_project_auth(self.project, force_refresh=force_refresh)
        if result.error:
            raise RuntimeError(result.error)
        self._auth_token = result.token or None
        self._auth_cookie = result.cookie or None
        raw_vars = result.extra.get("auth_vars")
        self._auth_vars = (
            {str(k): str(v) for k, v in raw_vars.items() if v is not None and str(v).strip()}
            if isinstance(raw_vars, dict)
            else {}
        )

        merged = build_project_headers(
            self.project.request_headers,
            token=self._auth_token,
            cookie=self._auth_cookie,
            auth_vars=self._auth_vars,
        )
        if headers_need_auth_placeholder(self.project.request_headers):
            if not self._auth_token and not self._auth_cookie and not self._auth_vars:
                raise RuntimeError(
                    "项目请求头含鉴权占位符，但未获取到鉴权变量；"
                    "请在项目管理中配置 Token 登录并确认执行引擎可访问登录接口"
                )
            if auth_placeholders_remain_in_headers(merged):
                raise RuntimeError(
                    "项目请求头中的鉴权占位符未成功替换，"
                    "请先在项目管理中「查看实际请求头」验证鉴权是否正常"
                )
        if self._auth_cookie and not any(k.lower() == "cookie" for k in merged):
            merged["Cookie"] = self._auth_cookie
        if self._auth_token and not any(
            k.lower() == "authorization" for k in merged
        ):
            merged.setdefault("Authorization", f"Bearer {self._auth_token}")
        if not any(str(k).lower() == "content-type" for k in merged):
            merged.setdefault("Content-Type", "application/json")
        if merged:
            self.client.session.headers.clear()
            self.client.session.headers.update(merged)
        if self._auth_cookie:
            seed_session_cookies(
                self.client.session,
                self._auth_cookie,
                domain=self.project.domain or "",
            )
        self._apply_wms_default_headers()
        self._auth_applied = True

    def refresh_cookie_from_jar(self) -> None:
        """HTTP 响应 Set-Cookie 写入 jar 后，刷新内存 Cookie 供下一条用例使用。"""
        latest = cookie_header_from_session(self.client.session)
        if latest:
            self._auth_cookie = latest

    @staticmethod
    def _apply_wms_default_referer(project: InterfaceProject, headers: Dict[str, str]) -> None:
        """WMS 表单接口常校验 Referer，未配置时按项目域名补默认来源页。"""
        if effective_auth_type(project) != AUTH_WMS_SSO:
            return
        if any(str(k).lower() == "referer" for k in headers):
            return
        domain = (project.domain or "").strip().rstrip("/")
        if not domain:
            return
        if not domain.startswith(("http://", "https://")):
            domain = f"https://{domain}"
        headers["Referer"] = f"{domain}/k3_ims/"

    def _apply_wms_default_headers(self) -> None:
        self._apply_wms_default_referer(self.project, self.client.session.headers)

    def build_request_headers_for_case(self, case: InterfaceTestCase) -> Dict[str, str]:
        """
        按「项目公共头 + 当前用例头」组装请求头。
        不复用 session 上一条用例遗留的 case_request_headers（避免 580 的 stdapi method 等污染 581）。
        Cookie 仍由 requests.Session 的 cookie jar 在发请求时自动带上（含前置接口 Set-Cookie）。
        """
        headers = build_project_headers(
            self.project.request_headers,
            token=self._auth_token,
            cookie=self._auth_cookie,
            auth_vars=self._auth_vars,
        )
        extra = parse_json_field(getattr(case, "case_request_headers", None), default={}) or {}
        if not isinstance(extra, dict):
            extra = {}
        headers = overlay_headers(headers, extra)
        self._apply_wms_default_referer(self.project, headers)
        merge_session_cookies_into_headers(headers, self.client.session)
        return headers

    def ensure_token(self) -> None:
        """兼容旧调用名。"""
        self.ensure_auth()

    def invalidate_auth_cache(self) -> None:
        project_id = int(getattr(self.project, "id", 0) or 0)
        if project_id:
            invalidate_project_auth(project_id)
        self._auth_applied = False
        self._auth_token = None
        self._auth_cookie = None
        self._auth_vars = {}

    def merged_request_headers(self) -> Dict[str, Any]:
        headers = dict(self.client.session.headers)
        if not any(str(k).lower() == "content-type" for k in headers):
            headers.setdefault("Content-Type", "application/json")
        return mask_headers(headers)
