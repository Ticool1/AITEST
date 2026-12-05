# -*- coding: utf-8 -*-
"""
内置请求参数占位符（日期 / 时间 / 随机 / UUID）。

执行用例和对话探针共用这一份。
"""
from __future__ import annotations

import random
import re
import string
import uuid
from datetime import datetime, timedelta
from typing import Any

_PLACEHOLDER_RE = re.compile(r"\$\{([^}]+)\}")

_CONTEXT_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_BUILTIN_SIMPLE = frozenset(
    {
        "today",
        "ts",
        "timestamp",
        "timestamp_s",
        "now",
        "uuid",
        "uuid_nodash",
    }
)


def is_context_variable_name(expr: str) -> bool:
    """是否为用例链 ${变量名}（非内置表达式）。"""
    name = (expr or "").strip()
    if not name or not _CONTEXT_VAR_RE.match(name):
        return False
    if name in _BUILTIN_SIMPLE:
        return False
    if name.startswith(("today", "date:", "random:", "randomStr:")):
        return False
    return True


def process_date_expression(expr: str) -> str:
    try:
        if expr.startswith("date:"):
            expr = expr[5:]

        output_format = "%Y-%m-%d"
        if "|" in expr:
            expr, custom_format = expr.split("|", 1)
            custom_format = custom_format.strip()
            if custom_format:
                output_format = custom_format

        today = datetime.now().date()

        if expr == "today":
            return today.strftime(output_format)

        if expr.startswith("today"):
            match = re.match(r"today([+-]\d+)d", expr)
            if match:
                days = int(match.group(1))
                return (today + timedelta(days=days)).strftime(output_format)

            match = re.match(r"today([+-]\d+)w", expr)
            if match:
                weeks = int(match.group(1))
                return (today + timedelta(weeks=weeks)).strftime(output_format)

            match = re.match(r"today([+-]\d+)m", expr)
            if match:
                months = int(match.group(1))
                return (today + timedelta(days=months * 30)).strftime(output_format)

        return expr
    except Exception:
        return expr


def _random_digits(length: int) -> str:
    n = max(1, min(int(length), 32))
    if n == 1:
        return str(random.randint(0, 9))
    first = str(random.randint(1, 9))
    rest = "".join(str(random.randint(0, 9)) for _ in range(n - 1))
    return first + rest


def _random_alnum(length: int) -> str:
    n = max(1, min(int(length), 64))
    alphabet = string.ascii_uppercase + string.digits
    return "".join(random.choice(alphabet) for _ in range(n))


def resolve_builtin_expression(expr: str) -> str | None:
    """解析内置 ${...} 表达式；无法识别时返回 None（保留原占位符）。"""
    raw = (expr or "").strip()
    if not raw:
        return None

    if raw in ("ts", "timestamp"):
        return str(int(datetime.now().timestamp() * 1000))

    if raw == "timestamp_s":
        return str(int(datetime.now().timestamp()))

    if raw == "uuid":
        return str(uuid.uuid4())

    if raw == "uuid_nodash":
        return uuid.uuid4().hex

    if raw == "now":
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if raw.startswith("now|"):
        fmt = raw[4:].strip() or "%Y-%m-%d %H:%M:%S"
        try:
            return datetime.now().strftime(fmt)
        except Exception:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if raw.startswith("random:"):
        part = raw[7:].strip()
        if part.isdigit():
            return _random_digits(int(part))
        return None

    if raw.startswith("randomStr:"):
        part = raw[10:].strip()
        if part.isdigit():
            return _random_alnum(int(part))
        return None

    if raw.startswith("today") or raw.startswith("date:"):
        return process_date_expression(raw)

    return None


def _replace_in_string(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        expr = match.group(1)
        resolved = resolve_builtin_expression(expr)
        if resolved is not None:
            return resolved
        return match.group(0)

    return _PLACEHOLDER_RE.sub(repl, text)


def resolve_builtin_placeholders(value: Any) -> Any:
    """递归替换 JSON / 字符串中的内置占位符。"""
    if isinstance(value, str):
        return _replace_in_string(value)
    if isinstance(value, list):
        return [resolve_builtin_placeholders(x) for x in value]
    if isinstance(value, dict):
        return {k: resolve_builtin_placeholders(v) for k, v in value.items()}
    return value
