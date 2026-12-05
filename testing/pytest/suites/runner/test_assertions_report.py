# -*- coding: utf-8 -*-
from runner.case_assert import build_assertion_report, run_response_assertions


def test_assertion_report_separates_rules_and_results():
    rules = '{"success": true, "data": "not_empty"}'
    resp = {"success": True, "data": [{"id": 1}, {"id": 2}]}
    passed, details = run_response_assertions(rules, resp, "{}", {})
    report = build_assertion_report(rules, details)

    assert report["response_assert"] == {"success": True, "data": "not_empty"}
    assert len(report["results"]) == 2
    data_item = next(d for d in report["results"] if d["field"] == "data")
    assert data_item["actual"] == "<list len=2>"
