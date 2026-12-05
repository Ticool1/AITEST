# -*- coding: utf-8 -*-
"""用例请求体类型、存储校验与 requests 参数组装。保存和执行共用这一份。"""
from __future__ import annotations

import json
from typing import Any

BODY_TYPE_NONE = "none"
BODY_TYPE_JSON = "json"
BODY_TYPE_FORM_URLENCODED = "form-urlencoded"
BODY_TYPE_FORM_DATA = "form-data"
BODY_TYPE_TEXT = "text"

DEFAULT_BODY_TYPE = BODY_TYPE_JSON

ALLOWED_BODY_TYPES = frozenset({
    BODY_TYPE_NONE,
    BODY_TYPE_JSON,
    BODY_TYPE_FORM_URLENCODED,
    BODY_TYPE_FORM_DATA,
    BODY_TYPE_TEXT,
})

BODY_TYPE_LABELS = {
    BODY_TYPE_NONE: "none",
    BODY_TYPE_JSON: "JSON",
    BODY_TYPE_FORM_URLENCODED: "x-www-form-urlencoded",
    BODY_TYPE_FORM_DATA: "form-data",
    BODY_TYPE_TEXT: "Text",
}


def normalize_body_type(raw: Any) -> str:
    value = str(raw or DEFAULT_BODY_TYPE).strip().lower()
    if value in ALLOWED_BODY_TYPES:
        return value
    aliases = {
        "form": BODY_TYPE_FORM_URLENCODED,
        "urlencoded": BODY_TYPE_FORM_URLENCODED,
        "multipart": BODY_TYPE_FORM_DATA,
        "plain": BODY_TYPE_TEXT,
    }
    return aliases.get(value, DEFAULT_BODY_TYPE)


def header_value_ci(headers: dict[str, Any] | None, name: str) -> str:
    target = (name or "").lower()
    if not target or not headers:
        return ""
    for key, val in headers.items():
        if str(key).lower() == target:
            return "" if val is None else str(val)
    return ""


def body_type_from_content_type(raw: Any) -> str | None:
    """从 Content-Type 推断 body_type；无法识别时返回 None。"""
    ct = str(raw or "").split(";", 1)[0].strip().lower()
    if not ct:
        return None
    if ct == "application/json" or ct.endswith("+json"):
        return BODY_TYPE_JSON
    if ct == "application/x-www-form-urlencoded":
        return BODY_TYPE_FORM_URLENCODED
    if ct == "multipart/form-data":
        return BODY_TYPE_FORM_DATA
    if ct == "text/plain" or ct.startswith("text/plain"):
        return BODY_TYPE_TEXT
    return None


def resolve_effective_body_type(
    body_type: str,
    headers: dict[str, Any],
    case_headers: dict[str, Any] | None = None,
) -> str:
    """用例 Content-Type / 显式 body_type 优先于项目公共头。"""
    bt = normalize_body_type(body_type)
    if bt == BODY_TYPE_NONE:
        return bt
    case_ct = header_value_ci(case_headers, "content-type")
    if case_ct:
        inferred = body_type_from_content_type(case_ct)
        return inferred or bt
    if bt != BODY_TYPE_JSON:
        return bt
    inferred = body_type_from_content_type(header_value_ci(headers, "content-type"))
    return inferred or bt


def content_type_for_body(body_type: str) -> str | None:
    bt = normalize_body_type(body_type)
    if bt == BODY_TYPE_JSON:
        return "application/json"
    if bt == BODY_TYPE_FORM_URLENCODED:
        return "application/x-www-form-urlencoded"
    if bt == BODY_TYPE_FORM_DATA:
        return "multipart/form-data"
    if bt == BODY_TYPE_TEXT:
        return "text/plain; charset=utf-8"
    return None


def _strip_content_type(headers: dict[str, Any]) -> None:
    for key in list(headers.keys()):
        if str(key).lower() == "content-type":
            del headers[key]


def apply_body_type_headers(headers: dict[str, Any], body_type: str) -> None:
    """按 body_type 设置或移除 Content-Type。

    body_type=none 表示无请求体：移除 Content-Type，避免项目默认 application/json
    导致对端尝试解析空 body（如 Gin param bind error: EOF）。
    form-data 必须去掉已有 Content-Type，交给 requests 生成带 boundary 的 multipart，
    否则会与项目里的 application/x-www-form-urlencoded 并存。
    """
    bt = normalize_body_type(body_type)
    if bt in (BODY_TYPE_NONE, BODY_TYPE_FORM_DATA):
        _strip_content_type(headers)
        return
    ct = content_type_for_body(body_type)
    if not ct:
        return
    existing = header_value_ci(headers, "content-type")
    if existing and body_type_from_content_type(existing) == bt:
        return
    if existing:
        return
    headers["Content-Type"] = ct


def build_requests_kwargs(method: str, body_type: str, body: Any) -> dict[str, Any]:
    m = (method or "GET").upper()
    bt = normalize_body_type(body_type)
    kwargs: dict[str, Any] = {}

    if m in ("GET", "HEAD"):
        if isinstance(body, dict):
            kwargs["params"] = body
        return kwargs

    if m == "DELETE":
        if isinstance(body, dict):
            kwargs["params"] = body
        elif body not in (None, "", {}):
            if bt == BODY_TYPE_JSON and isinstance(body, (dict, list)):
                kwargs["json"] = body
        return kwargs

    if bt == BODY_TYPE_NONE or body in (None, "", {}):
        return kwargs

    if bt == BODY_TYPE_TEXT:
        kwargs["data"] = "" if body is None else str(body)
        return kwargs

    if bt == BODY_TYPE_FORM_URLENCODED and isinstance(body, dict):
        kwargs["data"] = {k: "" if v is None else str(v) for k, v in body.items()}
        return kwargs

    if bt == BODY_TYPE_FORM_DATA and isinstance(body, dict):
        kwargs["files"] = {k: (None, str(v)) for k, v in body.items()}
        return kwargs

    if isinstance(body, (dict, list)):
        kwargs["json"] = body
    elif body is not None:
        kwargs["data"] = body
    return kwargs


def normalize_request_body(body_type: str, raw: Any, *, title: str = "") -> str:
    """按 body_type 规范化 request_params 存储文本。"""
    bt = normalize_body_type(body_type)
    prefix = f"用例「{title}」" if title else "用例"

    if bt == BODY_TYPE_NONE:
        return ""

    if bt == BODY_TYPE_TEXT:
        if raw is None:
            return ""
        if isinstance(raw, str):
            return raw
        return str(raw)

    if raw is None or raw == "":
        return "{}" if bt != BODY_TYPE_TEXT else ""

    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return "{}"
        if bt in (BODY_TYPE_JSON, BODY_TYPE_FORM_URLENCODED, BODY_TYPE_FORM_DATA):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{prefix}请求体不是合法 JSON：{exc}") from exc
            if bt == BODY_TYPE_JSON and not isinstance(parsed, (dict, list)):
                raise ValueError(f"{prefix}JSON 请求体须为对象或数组")
            if bt in (BODY_TYPE_FORM_URLENCODED, BODY_TYPE_FORM_DATA) and not isinstance(parsed, dict):
                raise ValueError(f"{prefix}表单请求体须为 JSON 对象（键值对）")
            return json.dumps(parsed, ensure_ascii=False)
        return stripped

    if isinstance(raw, (dict, list)):
        if bt in (BODY_TYPE_FORM_URLENCODED, BODY_TYPE_FORM_DATA) and not isinstance(raw, dict):
            raise ValueError(f"{prefix}表单请求体须为对象")
        return json.dumps(raw, ensure_ascii=False)

    return str(raw)
