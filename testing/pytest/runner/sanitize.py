# -*- coding: utf-8 -*-
"""SSE / 调试日志中的请求头、变量与响应体格式化（测试环境原样输出，不脱敏）。"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

BODY_PREVIEW_MAX = 0  # 0 表示不截断，与平台探针/调试展示完整响应体一致


def truncate_text(text: str, max_len: int = BODY_PREVIEW_MAX) -> str:
    if max_len is not None and max_len <= 0:
        return text
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"...(truncated, total={len(text)})"


def mask_headers(headers: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not headers:
        return {}
    return dict(headers)


def body_summary(body: Any, max_len: int = BODY_PREVIEW_MAX) -> Any:
    if body is None:
        return None
    if isinstance(body, (dict, list)):
        try:
            s = json.dumps(body, ensure_ascii=False, default=str)
        except Exception:
            s = str(body)
        return truncate_text(s, max_len)
    return truncate_text(str(body), max_len)


def mask_vars(vars_dict: Dict[str, Any]) -> Dict[str, Any]:
    return dict(vars_dict)


def response_preview(resp_json: Any, resp_text: str, max_len: int = BODY_PREVIEW_MAX) -> tuple[str, int]:
    if resp_json is not None:
        try:
            full = json.dumps(resp_json, ensure_ascii=False, default=str)
        except Exception:
            full = str(resp_json)
    else:
        full = resp_text or ""
    return truncate_text(full, max_len), len(full)
