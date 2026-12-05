"""探针前置用例：解析 extract 变量、按序执行前置并参数化本条用例。"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

from runner.builtin_placeholders import is_context_variable_name
from .interface_permissions import get_case_by_id
from .models import InterfaceTestCase
from .project_token_cache import _jsonpath_simple, parse_request_params

_MAX_PRE_CHAIN_DEPTH = 8
_PLACEHOLDER_RE = re.compile(r"\$\{([^}]+)\}")


def parse_pre_case_ids(pre: str) -> list[int]:
    ids: list[int] = []
    for part in (pre or '').replace('，', ',').split(','):
        part = part.strip()
        if part.isdigit():
            val = int(part)
            if val > 0 and val not in ids:
                ids.append(val)
    return ids


def draft_references_extract_vars(draft: dict[str, Any]) -> bool:
    """requestParams / url 是否引用 ${变量名}（不含内置日期/时间/随机/UUID 表达式）。"""
    return bool(missing_context_var_names(draft))


def missing_context_var_names(draft: dict[str, Any]) -> list[str]:
    """requestParams / url 中引用的业务上下文变量名（去重保序）。"""
    chunks = [
        str(draft.get('url') or ''),
        json.dumps(draft.get('requestParams') or {}, ensure_ascii=False),
    ]
    names: list[str] = []
    for m in _PLACEHOLDER_RE.finditer(''.join(chunks)):
        expr = m.group(1)
        if is_context_variable_name(expr):
            names.append(expr)
    return list(dict.fromkeys(names))


def sanitize_independent_case_draft(case: dict[str, Any]) -> dict[str, Any]:
    """批量/独立生成：去掉跨用例 extract 与 preCase，避免未保存前置用例导致探针失败。"""
    c = dict(case)
    c['extractData'] = ''
    c['preCase'] = ''
    c.pop('pre_case', None)
    return c


def parse_extract_bindings(spec: str) -> list[tuple[str, str]]:
    bindings: list[tuple[str, str]] = []
    for seg in (spec or '').split(';'):
        seg = seg.strip()
        if not seg or ':' not in seg:
            continue
        name, path = seg.split(':', 1)
        name = name.strip()
        path = path.strip()
        if name and path:
            bindings.append((name, path))
    return bindings


def extract_variables_from_body(body: Any, extract_spec: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, path in parse_extract_bindings(extract_spec):
        try:
            val = _jsonpath_simple(body, path)
        except Exception:
            continue
        if val is not None:
            out[name] = val
    return out


def apply_variables_to_value(value: Any, vars_map: dict[str, Any]) -> Any:
    if isinstance(value, str):

        def repl(m: re.Match[str]) -> str:
            expr = m.group(1)
            if not is_context_variable_name(expr):
                return m.group(0)
            key = expr
            if key in vars_map:
                return str(vars_map[key])
            return m.group(0)

        return _PLACEHOLDER_RE.sub(repl, value)
    if isinstance(value, list):
        return [apply_variables_to_value(x, vars_map) for x in value]
    if isinstance(value, dict):
        return {k: apply_variables_to_value(v, vars_map) for k, v in value.items()}
    return value


def case_row_to_probe_draft(row: InterfaceTestCase) -> dict[str, Any]:
    return {
        'title': row.title,
        'method': row.method,
        'url': row.url,
        'bodyType': getattr(row, 'body_type', None) or 'json',
        'requestParams': row.request_params,
        'caseRequestHeaders': getattr(row, 'case_request_headers', None) or '{}',
        'extractData': row.extract_data,
        'preCase': row.pre_case,
    }


def resolve_pre_case_variables(
    project,
    user,
    draft: dict[str, Any],
    *,
    probe_runner,
    visiting: set[int] | None = None,
) -> tuple[dict[str, Any], str]:
    """
    按 preCase 顺序执行前置用例探针，汇总 extract 变量。
    probe_runner: (draft_dict) -> ProbeResult，须含 response_body。
    返回 (vars_map, error_message)。
    """
    visiting = visiting or set()
    vars_map: dict[str, Any] = {}

    if not draft_references_extract_vars(draft):
        return vars_map, ''

    pre_ids = parse_pre_case_ids(str(draft.get('preCase') or draft.get('pre_case') or ''))
    if not pre_ids:
        missing = missing_context_var_names(draft)
        if missing:
            return vars_map, (
                f'请求参数引用了 {missing}，但未配置 preCase。'
                '请先保存前置用例并在明确要求串联后再参数化；'
                '当前可去掉 ${变量} 改用示例值独立试跑'
            )
        return vars_map, ''

    if len(visiting) > _MAX_PRE_CHAIN_DEPTH:
        return vars_map, '前置用例链路过深，已中止'

    for case_id in pre_ids:
        if case_id in visiting:
            continue
        visiting.add(case_id)

        if not user:
            return vars_map, f'无法加载前置用例 {case_id}（缺少用户上下文）'

        row = get_case_by_id(user, case_id)
        if not row:
            return vars_map, f'前置用例 {case_id} 不存在或无权访问'

        pre_draft = case_row_to_probe_draft(row)
        nested_vars, nested_err = resolve_pre_case_variables(
            project,
            user,
            pre_draft,
            probe_runner=probe_runner,
            visiting=visiting,
        )
        if nested_err:
            return vars_map, nested_err
        vars_map.update(nested_vars)

        pre_working = deepcopy(pre_draft)
        if nested_vars or vars_map:
            params = parse_request_params(pre_working.get('requestParams'))
            pre_working['requestParams'] = apply_variables_to_value(params, vars_map)

        pre_result = probe_runner(pre_working)
        if not pre_result.ok:
            err = pre_result.error or '前置用例探针失败'
            return vars_map, f'前置用例 {case_id}：{err}'

        extracted = extract_variables_from_body(
            pre_result.response_body,
            str(pre_draft.get('extractData') or pre_draft.get('extract_data') or ''),
        )
        vars_map.update(extracted)

    return vars_map, ''


def materialize_draft_for_probe(
    project,
    user,
    draft: dict[str, Any],
    *,
    probe_runner,
) -> tuple[dict[str, Any], str]:
    """合并前置变量后的用例草稿；无变量依赖时原样返回。"""
    working = deepcopy(draft)
    if not draft_references_extract_vars(working):
        working.pop('preCase', None)
        working.pop('pre_case', None)
        return working, ''

    vars_map, err = resolve_pre_case_variables(
        project,
        user,
        working,
        probe_runner=probe_runner,
    )
    if err:
        return working, err

    params = parse_request_params(working.get('requestParams'))
    working['requestParams'] = apply_variables_to_value(params, vars_map)
    return working, ''
