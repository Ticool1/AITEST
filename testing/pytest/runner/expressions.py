# -*- coding: utf-8 -*-
"""日期表达式、变量占位符、JSON 路径提取（与 YAML 驱动 test_spy_zlx 对齐）。"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict

from common.logger import get_logger
from runner.builtin_placeholders import resolve_builtin_placeholders

logger = get_logger(__name__)


def is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def get_by_path(data: Any, path: str) -> Any:
    """
    支持多级 key 和列表下标，如 data.list[0].mobile 或 data.[0].domain
    """
    if ".[" in path:
        path = path.replace(".[", "[")
    keys = path.split(".")
    for k in keys:
        if isinstance(data, dict):
            if "[" in k and k.endswith("]"):
                if k.startswith("["):
                    idx_str = k[1:-1]
                    if idx_str.isdigit():
                        if isinstance(data, list):
                            data = data[int(idx_str)]
                        else:
                            return None
                    else:
                        return None
                else:
                    k0, idx = k[:-1].split("[")
                    data = data.get(k0)
                    if isinstance(data, list):
                        data = data[int(idx)]
                    else:
                        return None
            else:
                data = data.get(k)
        elif isinstance(data, list):
            if k.startswith("[") and k.endswith("]"):
                idx_str = k[1:-1]
                if idx_str.isdigit():
                    data = data[int(idx_str)]
                else:
                    return None
            else:
                return None
        else:
            return None
    return data


def extract_from_response(resp_json: Any, extract_rule: Any, context: Dict[str, Any]) -> Dict[str, Any]:
    """从响应中提取变量，写入 context；返回本次提取的键值（用于 SSE）。"""
    extracted: Dict[str, Any] = {}
    if not extract_rule or is_missing(extract_rule):
        return extracted

    for rule in str(extract_rule).split(";"):
        if ":" not in rule:
            continue
        var, path = rule.split(":", 1)
        var, path = var.strip(), path.strip()
        value = get_by_path(resp_json, path)
        if isinstance(value, str):
            value = value.strip()
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        logger.debug("提取变量: %s = %s (路径: %s)", var, value, path)
        context[var] = value
        extracted[var] = value
    return extracted


def process_expressions(template: Any) -> Any:
    """内置占位符（日期/时间/随机/UUID）；未识别的 ${...} 留给 replace_placeholders。"""
    return resolve_builtin_placeholders(template)


def replace_placeholders(template: Any, context: Dict[str, Any], preserve_type: bool = False) -> Any:
    def replacer(match: re.Match) -> str:
        key = match.group(1)
        if key in context and context[key] is not None:
            return str(context[key])
        raise ValueError(f"参数 {key} 未被提取，无法替换！")

    if isinstance(template, dict):
        return {
            k: replace_placeholders(v, context, preserve_type=preserve_type)
            for k, v in template.items()
        }
    if isinstance(template, list):
        return [
            replace_placeholders(item, context, preserve_type=preserve_type) for item in template
        ]
    if isinstance(template, str):
        if preserve_type:
            full_placeholder = re.fullmatch(r"\$\{(\w+)}", template)
            if full_placeholder:
                key = full_placeholder.group(1)
                if key in context and context[key] is not None:
                    return context[key]
                raise ValueError(f"参数 {key} 未被提取，无法替换！")
        return re.sub(r"\$\{(\w+)}", replacer, template)
    return template


def parse_json_field(raw: Any, default: Any = None) -> Any:
    """解析 DB 中的 JSON 文本字段。"""
    if raw is None or is_missing(raw):
        return default
    if isinstance(raw, (dict, list)):
        return raw
    s = str(raw).strip()
    if not s:
        return default
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return raw
