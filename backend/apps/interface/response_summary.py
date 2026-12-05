"""将 HTTP 响应压缩为供 LLM / 前端展示的 Response Summary。"""
from __future__ import annotations

import json
from typing import Any

# 优先平铺的常见业务字段
_PREFERRED_KEYS = (
    'msg',
    'message',
    'success',
    'hasError',
    'code',
    'error',
    'errno',
    'errMsg',
)

_PREVIEW_MAX_LEN = 2000
_DISPLAY_MAX_LINES = 30
_DISPLAY_MAX_CHARS = 6000


def _serialize_body_for_display(body: Any) -> str:
    if body is None:
        return ''
    try:
        if isinstance(body, (dict, list)):
            return json.dumps(body, ensure_ascii=False, indent=2)
        return str(body)
    except (TypeError, ValueError):
        return str(body)


def truncate_body_text_for_display(
    text: str,
    *,
    max_lines: int = _DISPLAY_MAX_LINES,
    max_chars: int = _DISPLAY_MAX_CHARS,
) -> tuple[str, bool]:
    """按行数/字符数截断格式化后的响应文本，保留原文样式。"""
    if not text:
        return '', False
    truncated = False
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = '\n'.join(lines[:max_lines])
        truncated = True
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + '\n…（已截断）'
        truncated = True
    elif truncated:
        text = text.rstrip() + f'\n…（已截断，仅展示前{max_lines}行）'
    return text, truncated


def _truncate_str(value: str, max_len: int = 120) -> str:
    if len(value) <= max_len:
        return value
    return value[: max_len - 3] + '...'


def format_response_preview(body: Any, max_len: int = _PREVIEW_MAX_LEN) -> str:
    """探针失败时供前端展示的响应原文（按行/字符截断，不改写结构）。"""
    text, _ = truncate_body_text_for_display(
        _serialize_body_for_display(body),
        max_chars=max_len,
    )
    return text


def _summarize_value(key: str, value: Any, out: dict[str, Any]) -> None:
    if isinstance(value, list):
        out[f'{key}_len'] = len(value)
        if value and isinstance(value[0], dict):
            out[f'{key}_item_keys'] = list(value[0].keys())[:12]
    elif isinstance(value, dict):
        out[f'{key}_keys'] = list(value.keys())[:20]
        if 'list' in value and isinstance(value['list'], list):
            out[f'{key}.list_len'] = len(value['list'])
    elif isinstance(value, str):
        out[key] = _truncate_str(value)
    elif isinstance(value, (bool, int, float)) or value is None:
        out[key] = value


def build_response_display(
    status_code: int,
    body: Any,
    *,
    probe_error: str = '',
) -> dict[str, Any]:
    """供前端卡片展示：保留原始响应体，超长时仅存前若干行/字符的格式化文本。"""
    out: dict[str, Any] = {'status': int(status_code)}
    if probe_error:
        out['probe_error'] = probe_error
    if body is None:
        return out

    serialized = _serialize_body_for_display(body)
    truncated_text, is_truncated = truncate_body_text_for_display(serialized)
    if is_truncated:
        out['body_preview'] = truncated_text
        out['truncated'] = True
        return out

    if isinstance(body, (dict, list, str, int, float, bool)):
        out['body'] = body
    else:
        out['body'] = serialized
    return out


def summarize_response_body(
    status_code: int,
    body: Any,
    *,
    probe_error: str = '',
) -> dict[str, Any]:
    """生成扁平摘要，例如 {"status":200,"success":true,"data_len":50}。"""
    summary: dict[str, Any] = {'status': int(status_code)}

    if probe_error:
        summary['probe_error'] = probe_error

    if body is None:
        summary['body'] = None
        return summary

    if isinstance(body, (str, int, float, bool)):
        summary['body'] = body if not isinstance(body, str) else _truncate_str(body)
        if probe_error:
            summary['response_preview'] = format_response_preview(body)
        return summary

    if isinstance(body, list):
        summary['body_len'] = len(body)
        if body and isinstance(body[0], dict):
            summary['body_item_keys'] = list(body[0].keys())[:12]
        if probe_error:
            summary['response_preview'] = format_response_preview(body)
        return summary

    if not isinstance(body, dict):
        summary['body_type'] = type(body).__name__
        if probe_error:
            summary['response_preview'] = format_response_preview(body)
        return summary

    for key in _PREFERRED_KEYS:
        if key in body:
            summary[key] = body[key]

    for key, value in body.items():
        if key in summary:
            continue
        _summarize_value(key, value, summary)

    if probe_error:
        summary['response_preview'] = format_response_preview(body)

    return summary


def summary_to_display(summary: dict[str, Any]) -> str:
    return json.dumps(summary, ensure_ascii=False, separators=(',', ':'))
