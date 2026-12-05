# -*- coding: utf-8 -*-
"""pre_case 依赖拓扑排序与环检测。"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple

from runner.db import (
    InterfaceTestCase,
    InvalidPreCaseRefError,
    case_key,
    parse_pre_case_refs,
)


def topological_sort_cases(
    cases: List[InterfaceTestCase],
    order_index: Dict[str, int],
) -> Tuple[Optional[List[InterfaceTestCase]], Optional[str]]:
    """
    按 pre_case（前置用例数据库 id，字符串）拓扑排序；同层节点按 order_index 稳定排序。
    返回 (排序后列表, 错误信息)。
    """
    if not cases:
        return [], None

    by_key: Dict[str, InterfaceTestCase] = {case_key(c): c for c in cases}
    in_degree: Dict[str, int] = {case_key(c): 0 for c in cases}
    graph: Dict[str, List[str]] = defaultdict(list)

    for c in cases:
        try:
            pre_refs = parse_pre_case_refs(c.pre_case)
        except InvalidPreCaseRefError as e:
            return None, str(e)
        for pre in pre_refs:
            if pre not in by_key:
                return None, f"前置用例 {pre} 不存在（项目 {c.project_name}/{c.system_name}）"
            graph[pre].append(case_key(c))
            in_degree[case_key(c)] += 1

    def sort_key(key: str) -> int:
        return order_index.get(key, 10**9)

    ready = sorted([k for k, deg in in_degree.items() if deg == 0], key=sort_key)
    queue: deque[str] = deque(ready)
    result_keys: List[str] = []

    while queue:
        key = queue.popleft()
        result_keys.append(key)
        for nxt in sorted(graph.get(key, []), key=sort_key):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                queue.append(nxt)

    if len(result_keys) != len(cases):
        return None, "pre_case 存在循环依赖"

    return [by_key[k] for k in result_keys], None


def expand_with_dependencies(
    cases: List[InterfaceTestCase],
    fetch_predecessor,
) -> Tuple[List[InterfaceTestCase], Optional[str]]:
    """
    自动补拉不在批次内的前置用例（按数据库 id）。
    fetch_predecessor(case, pre_ref) -> Optional[InterfaceTestCase]
    """
    by_key: Dict[str, InterfaceTestCase] = {case_key(c): c for c in cases}
    order_index = {case_key(c): i for i, c in enumerate(cases)}

    changed = True
    while changed:
        changed = False
        for c in list(by_key.values()):
            pre_raw = (c.pre_case or "").strip()
            if not pre_raw:
                continue
            try:
                pre_refs = parse_pre_case_refs(pre_raw)
            except InvalidPreCaseRefError as e:
                return list(by_key.values()), str(e)
            for pre in pre_refs:
                if pre in by_key:
                    continue
                try:
                    pred = fetch_predecessor(c, pre)
                except InvalidPreCaseRefError as e:
                    return list(by_key.values()), str(e)
                if pred is None:
                    return list(by_key.values()), f"前置用例 {pre} 在数据库中不存在"
                pred_key = case_key(pred)
                if pred_key not in by_key:
                    by_key[pred_key] = pred
                    order_index.setdefault(pred_key, order_index.get(case_key(c), 0) - 1)
                    changed = True

    return list(by_key.values()), None
