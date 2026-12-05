"""解析项目 request_headers 文本（兼容严格 JSON 与常见非标准写法）。"""
from __future__ import annotations

import ast
import json
import re
from typing import Any


def _normalize_header_map(data: Any) -> dict[str, str]:
    if not isinstance(data, dict):
        raise ValueError('请求头必须是 JSON 对象（键值对）')
    out: dict[str, str] = {}
    for k, v in data.items():
        key = str(k).strip()
        if not key:
            continue
        out[key] = str(v) if v is not None else ''
    return out


# 常见误写：值未加引号，如 "authorization":{{token}}
_BARE_PLACEHOLDER_RE = re.compile(
    r':\s*(\{\{[^{}]+\}\}|\$\{[^{}]+\})',
    re.IGNORECASE,
)


def _quote_bare_placeholders(text: str) -> str:
    """将 :{{token}} / :${token} 自动补为 :\"{{token}}\"，避免非标准 JSON。"""
    return _BARE_PLACEHOLDER_RE.sub(lambda m: f': "{m.group(1)}"', text)


def _strip_json_comments(text: str) -> str:
    """去掉 // 与 /* */ 注释，便于解析带注释的配置。"""
    without_block = re.sub(r'/\*[\s\S]*?\*/', '', text)
    lines = []
    for line in without_block.splitlines():
        if '//' in line:
            line = line.split('//', 1)[0]
        lines.append(line)
    return '\n'.join(lines)


def _try_json(text: str) -> dict[str, str]:
    return _normalize_header_map(json.loads(text))


def _try_ast_dict(text: str) -> dict[str, str]:
    """支持 Python 字面量 / 单引号 dict，与部分手工配置习惯一致。"""
    value = ast.literal_eval(text)
    return _normalize_header_map(value)


def apply_default_request_headers(headers: dict[str, str]) -> dict[str, str]:
    """补全项目公共请求头默认值（未配置 Content-Type 时默认 JSON）。"""
    out = dict(headers)
    if not any(k.lower() == 'content-type' for k in out):
        out.setdefault('Content-Type', 'application/json')
    out.setdefault('Accept', 'application/json, text/plain, */*')
    return out


def parse_request_headers(raw: str) -> dict[str, str]:
    """
    解析项目请求头。依次尝试：标准 JSON → 去注释后 JSON → Python 字面量 dict。
    与执行引擎侧配置习惯对齐，避免探针因严格 json.loads 单独失败。
    """
    text = _quote_bare_placeholders((raw or '').strip())
    if not text:
        return {}

    attempts: list[tuple[str, Any]] = [
        ('json', lambda t: _try_json(t)),
        ('json_quoted_placeholders', lambda t: _try_json(_quote_bare_placeholders(t))),
        ('json_no_comments', lambda t: _try_json(_strip_json_comments(t))),
        ('python_literal', lambda t: _try_ast_dict(t)),
        ('python_literal_no_comments', lambda t: _try_ast_dict(_strip_json_comments(t))),
    ]

    errors: list[str] = []
    for name, fn in attempts:
        try:
            return fn(text)
        except (json.JSONDecodeError, ValueError, SyntaxError) as exc:
            errors.append(f'{name}: {exc}')
            continue

    detail = errors[0] if errors else '未知格式'
    raise ValueError(
        '项目请求头无法解析为键值对。请使用标准 JSON（双引号），'
        f'或在项目管理中修正后重试。示例：{{"Authorization": "Bearer {{token}}"}}。详情：{detail}'
    )
