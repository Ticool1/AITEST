# -*- coding: utf-8 -*-
"""用例 response_assert 规则。通用 HTTP 断言在 common.assertion。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from runner.expressions import (
    get_by_path,
    is_missing,
    parse_json_field,
    process_expressions,
    replace_placeholders,
)


def run_response_assertions(
    response_assert: Any,
    resp_json: Any,
    resp_text: str,
    context: Dict[str, Any],
) -> Tuple[bool, List[Dict[str, Any]]]:
    """
    执行 res 字典断言，返回 (是否全部通过, details 列表)。
    """
    details: List[Dict[str, Any]] = []
    if not response_assert or is_missing(response_assert):
        return True, details

    try:
        expected = parse_json_field(response_assert, default={})
        if isinstance(expected, dict) and not expected:
            return True, details
        if isinstance(expected, str) and not str(expected).strip().startswith("{"):
            passed = str(expected) in (resp_text or "")
            details.append(
                {
                    "field": "contains",
                    "rule": "text_contains",
                    "expected": expected,
                    "actual": None,
                    "passed": passed,
                }
            )
            return passed, details

        if isinstance(expected, dict):
            expected = process_expressions(copy_dict(expected))
            expected = replace_placeholders(expected, context, preserve_type=True)

        for k, v in expected.items():
            actual = get_by_path(resp_json, k) if k != "contains" else None
            if k == "contains":
                passed = v in (resp_text or "")
                details.append(
                    {
                        "field": k,
                        "rule": "contains",
                        "expected": v,
                        "actual": None,
                        "passed": passed,
                    }
                )
            elif v == "not_null":
                passed = actual is not None
                details.append(
                    {
                        "field": k,
                        "rule": "not_null",
                        "expected": "not_null",
                        "actual": actual,
                        "passed": passed,
                    }
                )
            elif v == "not_empty":
                passed = actual not in (None, "", [], {})
                details.append(
                    {
                        "field": k,
                        "rule": "not_empty",
                        "expected": "not_empty",
                        "actual": actual,
                        "passed": passed,
                    }
                )
            elif v == "empty":
                passed = actual in (None, "", [], {})
                details.append(
                    {
                        "field": k,
                        "rule": "empty",
                        "expected": "empty",
                        "actual": actual,
                        "passed": passed,
                    }
                )
            else:
                passed = str(actual) == str(v)
                details.append(
                    {
                        "field": k,
                        "rule": "equals",
                        "expected": v,
                        "actual": actual,
                        "passed": passed,
                    }
                )

        all_passed = all(d["passed"] for d in details)
        return all_passed, details
    except Exception as e:
        details.append(
            {
                "field": "*",
                "rule": "error",
                "expected": None,
                "actual": str(e),
                "passed": False,
            }
        )
        return False, details


def copy_dict(d: Dict[str, Any]) -> Dict[str, Any]:
    return json.loads(json.dumps(d, ensure_ascii=False, default=str))


def _summarize_value(value: Any, max_len: int = 500) -> Any:
    """报告用：大对象不整段 dump，避免断言明细刷屏。"""
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        s = str(value)
        if len(s) <= max_len:
            return value
        return s[:max_len] + f"...(len={len(s)})"
    if isinstance(value, list):
        return f"<list len={len(value)}>"
    if isinstance(value, dict):
        return f"<dict keys={len(value)}>"
    s = json.dumps(value, ensure_ascii=False, default=str)
    if len(s) <= max_len:
        return value
    return s[:max_len] + f"...(truncated, len={len(s)})"


def format_assertion_detail_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """单条断言执行结果（供 Allure 断言明细）。"""
    out = dict(item)
    if "actual" in out:
        out["actual"] = _summarize_value(out.get("actual"))
    return out


def build_assertion_report(
    response_assert: Any,
    details: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    断言明细 = 库表 response_assert（规则） + 逐条执行结果，二者分开。
    """
    rules = parse_json_field(response_assert, default=None)
    if rules is None or is_missing(rules):
        rules_display: Any = None
        rules_note = "未配置 response_assert，仅校验 HTTP 200"
    elif isinstance(rules, dict) and not rules:
        rules_display = {}
        rules_note = "response_assert 为 {}，仅校验 HTTP 200"
    else:
        rules_display = rules
        rules_note = None

    report: Dict[str, Any] = {
        "response_assert": rules_display,
        "results": [format_assertion_detail_item(d) for d in details],
    }
    if rules_note:
        report["note"] = rules_note
    return report
