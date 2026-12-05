# -*- coding: utf-8 -*-
import pytest

from runner.db import InterfaceTestCase, InvalidPreCaseRefError, normalize_pre_case_ref
from runner.topology import expand_with_dependencies, topological_sort_cases
from runner.db import case_key


def _case(db_id: int, pre=None):
    return InterfaceTestCase(
        id=db_id,
        user_id=1,
        project_name="p",
        system_name="s",
        title=f"case-{db_id}",
        url="/",
        method="GET",
        request_params=None,
        response_assert=None,
        extract_data=None,
        pre_case=str(pre) if pre is not None else None,
        skipped=False,
        wait_seconds=0,
    )


def test_topological_chain():
    cases = [_case(1), _case(2, pre=1), _case(3, pre=2)]
    order_index = {case_key(c): i for i, c in enumerate(cases)}
    sorted_cases, err = topological_sort_cases(cases, order_index)
    assert err is None
    assert [c.id for c in sorted_cases] == [1, 2, 3]


def test_cycle_detected():
    cases = [_case(1, pre=2), _case(2, pre=1)]
    order_index = {case_key(c): i for i, c in enumerate(cases)}
    sorted_cases, err = topological_sort_cases(cases, order_index)
    assert sorted_cases is None
    assert "循环" in err


def test_invalid_pre_case_ref_rejected():
    cases = [_case(1, pre="AD_LIST_01")]
    order_index = {case_key(c): i for i, c in enumerate(cases)}
    sorted_cases, err = topological_sort_cases(cases, order_index)
    assert sorted_cases is None
    assert "请改为数据库 id" in err


def test_normalize_pre_case_ref_accepts_digits_only():
    assert normalize_pre_case_ref("12") == "12"
    assert normalize_pre_case_ref("12,15") == "12"
    with pytest.raises(InvalidPreCaseRefError, match="请改为数据库 id"):
        normalize_pre_case_ref("AD_LIST_01")


def test_expand_with_dependencies_invalid_pre():
    cases = [_case(2, pre="LEGACY_CODE")]
    expanded, err = expand_with_dependencies(cases, lambda _c, _p: None)
    assert "请改为数据库 id" in err
