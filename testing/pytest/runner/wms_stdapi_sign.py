# -*- coding: utf-8 -*-
"""WMS 开放网关 /stdapi 路径 MD5 签名（与 Apifox 前置脚本、平台探针一致）。"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any
from urllib.parse import urlparse

from runner.body_type import (
    BODY_TYPE_JSON,
    BODY_TYPE_TEXT,
    build_requests_kwargs,
    normalize_body_type,
)

WMS_STDAPI_SECRET = "123456"
_STDAPI_GATEWAY_KEYS = ("appKey", "subappkey", "version")
_STDAPI_CONTENT_TYPE = "text/plain"


def is_wms_stdapi_path(full_url: str) -> bool:
    try:
        path = urlparse(full_url or "").path.lower()
    except ValueError:
        path = (full_url or "").lower()
    return "/stdapi" in path


def parse_stdapi_gateway_config(auth_config: Any) -> dict[str, str]:
    cfg: dict[str, Any] = {}
    if isinstance(auth_config, dict):
        cfg = auth_config
    elif isinstance(auth_config, str) and auth_config.strip():
        try:
            parsed = json.loads(auth_config)
            cfg = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            cfg = {}
    stdapi = cfg.get("stdapi") or {}
    if not isinstance(stdapi, dict):
        return {}
    out: dict[str, str] = {}
    for key in _STDAPI_GATEWAY_KEYS:
        val = stdapi.get(key)
        if val is not None and str(val).strip():
            out[key] = str(val).strip()
    return out


def merge_wms_stdapi_gateway_headers(
    full_url: str,
    headers: dict[str, Any],
    gateway_config: dict[str, str] | None,
) -> None:
    if not gateway_config or not is_wms_stdapi_path(full_url):
        return
    for key, val in gateway_config.items():
        lookup = "appkey" if key == "appKey" else key.lower()
        if not _header_value(headers, lookup):
            headers[key] = val


def _header_value(headers: dict[str, Any], *names: str) -> str:
    lowered = {n.lower() for n in names}
    for key, val in headers.items():
        if str(key).lower() in lowered:
            return "" if val is None else str(val)
    return ""


def should_apply_wms_stdapi_sign(full_url: str, headers: dict[str, Any]) -> bool:
    if not is_wms_stdapi_path(full_url):
        return False
    return bool(_header_value(headers, "appkey") and _header_value(headers, "method"))


def body_raw_for_sign(method: str, body_type: str, params: Any) -> str:
    m = (method or "GET").upper()
    if m in ("GET", "HEAD"):
        return ""

    bt = normalize_body_type(body_type)
    if params in (None, "", {}):
        return ""

    if bt == BODY_TYPE_TEXT:
        return str(params)

    if isinstance(params, (dict, list)):
        return json.dumps(params, ensure_ascii=False, separators=(",", ":"))

    return str(params)


def compute_wms_stdapi_sign(
    headers: dict[str, Any],
    body_raw: str,
    *,
    secret: str = WMS_STDAPI_SECRET,
    timestamp_ms: str | None = None,
) -> tuple[str, str]:
    ts = timestamp_ms or str(int(time.time() * 1000))
    app_key = _header_value(headers, "appkey")
    customer_id = _header_value(headers, "subappkey")
    method_name = _header_value(headers, "method")
    version = _header_value(headers, "version")

    header_str = (
        f"app_key{app_key}"
        f"customerId{customer_id}"
        f"formatjson"
        f"method{method_name}"
        f"sign_methodMD5"
        f"timestamp{ts}"
        f"v{version}"
    )
    plain = f"{secret}{header_str}{body_raw or ''}{secret}"
    sign = hashlib.md5(plain.encode("utf-8")).hexdigest().upper()
    return sign, ts


def apply_wms_stdapi_sign_headers(headers: dict[str, Any], body_raw: str) -> None:
    sign, ts = compute_wms_stdapi_sign(headers, body_raw)
    headers["timestamp"] = ts
    headers["sign"] = sign


def build_http_extra_with_stdapi_sign(
    full_url: str,
    method: str,
    body_type: str,
    params: Any,
    headers: dict[str, Any],
    *,
    stdapi_gateway_config: dict[str, str] | None = None,
) -> dict[str, Any]:
    merge_wms_stdapi_gateway_headers(full_url, headers, stdapi_gateway_config)
    extra = build_requests_kwargs(method, body_type, params)
    if not should_apply_wms_stdapi_sign(full_url, headers):
        return extra

    body_raw = body_raw_for_sign(method, body_type, params)
    apply_wms_stdapi_sign_headers(headers, body_raw)
    headers["Content-Type"] = _STDAPI_CONTENT_TYPE

    bt = normalize_body_type(body_type)
    if bt in (BODY_TYPE_JSON, BODY_TYPE_TEXT) and ("json" in extra or "data" in extra or body_raw):
        extra.pop("json", None)
        if body_raw:
            extra["data"] = body_raw.encode("utf-8")
    return extra


def enrich_stdapi_case_headers_for_save(
    url: str,
    case_headers: dict[str, str] | None,
    probe_headers: dict[str, str] | None,
) -> dict[str, str]:
    """保存用例时：/stdapi 路径且缺少 method 时，从会话网关头补全。"""
    if "/stdapi" not in (url or ""):
        return dict(case_headers or {})
    out = dict(case_headers or {})
    if _header_value(out, "method"):
        return out
    if probe_headers:
        method = _header_value(probe_headers, "method")
        if method:
            out["method"] = method
    return out
