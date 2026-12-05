# -*- coding: utf-8 -*-
from unittest.mock import MagicMock

import requests

from runner.cookie_sync import (
    merge_session_cookies_into_headers,
    parse_cookie_header,
    seed_session_cookies,
)


def test_merge_session_cookies_jar_overrides_stale_header():
    session = requests.Session()
    session.cookies.set("K3IMS_JSESSIONID", "after-580", domain="wms-test.example.com", path="/")
    headers = {"Cookie": "K3IMS_JSESSIONID=login-only; sid=1", "Content-Type": "form"}
    merge_session_cookies_into_headers(headers, session)
    cookies = parse_cookie_header(headers["Cookie"])
    assert cookies["K3IMS_JSESSIONID"] == "after-580"
    assert cookies["sid"] == "1"


def test_seed_session_cookies_then_merge():
    session = requests.Session()
    seed_session_cookies(session, "a=1; b=2", domain="https://wms-test.example.com")
    session.cookies.set("b", "updated", domain="wms-test.example.com", path="/")
    headers: dict[str, str] = {"Cookie": "a=1; b=2"}
    merge_session_cookies_into_headers(headers, session)
    cookies = parse_cookie_header(headers["Cookie"])
    assert cookies["a"] == "1"
    assert cookies["b"] == "updated"
