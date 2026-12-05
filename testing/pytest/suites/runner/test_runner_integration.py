# -*- coding: utf-8 -*-
import json
from unittest.mock import MagicMock, patch

import pytest

from runner.db import InterfaceProject, InterfaceTestCase, PlatformCaseRepository
from runner.execute import PlatformCaseRunner


def _case(
    db_id,
    pre=None,
    skipped=False,
    response_assert='{"code": 0}',
):
    return InterfaceTestCase(
        id=db_id,
        user_id=1,
        project_name="demo",
        system_name="api",
        title=f"title-{db_id}",
        url="/ping",
        method="GET",
        request_params=None,
        response_assert=response_assert,
        extract_data=None,
        pre_case=str(pre) if pre is not None else None,
        skipped=skipped,
        wait_seconds=0,
    )


def _project():
    return InterfaceProject(
        id=1,
        user_id=1,
        name="demo",
        system_name="api",
        domain="https://example.com",
        auth_type="none",
        auth_config=None,
        request_headers='{"X-Test": "1"}',
        token_login_url=None,
        token_login_method="POST",
        token_login_params=None,
        token_extract_jsonpath=None,
        status="active",
    )


def _collect_events(case_ids, **kwargs):
    repo = MagicMock(spec=PlatformCaseRepository)
    c1 = _case(1)
    c2 = _case(2, response_assert='{"code": 1}')
    repo.fetch_cases_by_ids.return_value = {1: c1, 2: c2}
    repo.fetch_project.return_value = _project()
    repo.fetch_case_by_pre_ref.return_value = None
    repo.close = MagicMock()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"code": 0}'
    mock_resp.text = '{"code": 0}'
    mock_resp.json.return_value = {"code": 0}
    mock_resp.headers = {}

    runner = PlatformCaseRunner(repository=repo)
    events = []

    with patch.object(
        runner,
        "_execute_one_case",
        wraps=runner._execute_one_case,
    ):
        with patch(
            "common.http_client.HttpClient.request",
            return_value=mock_resp,
        ):
            for evt in runner.run_stream(case_ids, **kwargs):
                events.append(evt)
    return events


def test_sse_sequence_run_start_to_run_end():
    events = _collect_events([1, 2])
    types = [e["type"] for e in events]
    assert types[0] == "run_start"
    assert types[-1] == "run_end"
    assert "case_start" in types
    assert "case_end" in types


def test_sse_case_id_matches_db_id():
    events = _collect_events([1])
    starts = [e for e in events if e["type"] == "case_start"]
    assert len(starts) == 1
    assert starts[0]["case_id"] == "1"
    assert starts[0]["db_id"] == 1


def test_skipped_emits_case_skipped():
    repo = MagicMock(spec=PlatformCaseRepository)
    c1 = _case(1, skipped=True)
    repo.fetch_cases_by_ids.return_value = {1: c1}
    repo.fetch_project.return_value = _project()
    repo.close = MagicMock()
    runner = PlatformCaseRunner(repository=repo)
    events = list(runner.run_stream([1]))
    types = [e["type"] for e in events]
    assert "case_skipped" in types
    assert not any(e["type"] == "request" for e in events)


def test_stop_on_failure_stops_second_case():
    repo = MagicMock(spec=PlatformCaseRepository)
    c1 = _case(1, response_assert='{"code": 99}')
    c2 = _case(2)
    repo.fetch_cases_by_ids.return_value = {1: c1, 2: c2}
    repo.fetch_project.return_value = _project()
    repo.fetch_case_by_pre_ref.return_value = None
    repo.close = MagicMock()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = b'{"code": 0}'
    mock_resp.text = '{"code": 0}'
    mock_resp.json.return_value = {"code": 0}
    mock_resp.headers = {}

    runner = PlatformCaseRunner(repository=repo)
    with patch("common.http_client.HttpClient.request", return_value=mock_resp):
        types_by_id = {}
        for evt in runner.run_stream([1, 2], stop_on_failure=True):
            if evt["type"] == "case_start":
                types_by_id[evt["db_id"]] = True

    assert 1 in types_by_id
    assert 2 not in types_by_id
