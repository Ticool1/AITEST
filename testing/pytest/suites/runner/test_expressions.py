# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
import re
import uuid

from runner.builtin_placeholders import is_context_variable_name
from runner.expressions import (
    extract_from_response,
    get_by_path,
    process_expressions,
    replace_placeholders,
)


def test_process_today_offset():
    out = process_expressions({"start": "${today-7d}", "end": "${today}"})
    today = datetime.now().date()
    assert out["end"] == today.strftime("%Y-%m-%d")
    assert out["start"] == (today - timedelta(days=7)).strftime("%Y-%m-%d")


def test_process_today_plus_offset():
    out = process_expressions({"d": "${today+3d}"})
    today = datetime.now().date()
    assert out["d"] == (today + timedelta(days=3)).strftime("%Y-%m-%d")


def test_process_timestamp_and_now():
    out = process_expressions(
        {"ts": "${ts}", "now": "${now}", "sec": "${timestamp_s}"}
    )
    assert out["ts"].isdigit() and len(out["ts"]) == 13
    assert out["sec"].isdigit() and len(out["sec"]) == 10
    assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", out["now"])


def test_process_random_and_uuid():
    out = process_expressions(
        {
            "digits": "${random:6}",
            "alnum": "${randomStr:8}",
            "id": "${uuid}",
            "trace": "${uuid_nodash}",
        }
    )
    assert len(out["digits"]) == 6 and out["digits"].isdigit()
    assert len(out["alnum"]) == 8 and out["alnum"].isalnum()
    uuid.UUID(out["id"])
    assert len(out["trace"]) == 32 and "-" not in out["trace"]


def test_process_prefix_combo():
    out = process_expressions({"refNo": "RDR${random:8}"})
    assert out["refNo"].startswith("RDR")
    assert len(out["refNo"]) == 3 + 8


def test_context_variable_detection():
    assert not is_context_variable_name("today")
    assert not is_context_variable_name("random:6")
    assert is_context_variable_name("firstId")


def test_replace_placeholders_preserve_type():
    ctx = {"id": 42, "name": "x"}
    assert replace_placeholders("${id}", ctx, preserve_type=True) == 42
    assert replace_placeholders("uid=${id}", ctx) == "uid=42"


def test_get_by_path_nested():
    data = {"data": {"list": [{"mobile": "17310076421"}]}}
    assert get_by_path(data, "data.list[0].mobile") == "17310076421"


def test_extract_from_response_coerces_numeric_id_to_string():
    ctx: dict = {}
    extracted = extract_from_response(
        {"data": 300000022332, "success": True},
        "preciseValue: data",
        ctx,
    )
    assert extracted["preciseValue"] == "300000022332"
    assert isinstance(ctx["preciseValue"], str)
