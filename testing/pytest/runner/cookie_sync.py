# -*- coding: utf-8 -*-
"""Session Cookie 与请求头 Cookie 同步（前置用例 Set-Cookie 后，后续用例须带上最新会话）。"""
from __future__ import annotations

from typing import Dict
from urllib.parse import urlparse

import requests


def parse_cookie_header(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (text or "").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        name = name.strip()
        if name:
            out[name] = value.strip()
    return out


def format_cookie_header(cookies: Dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


def seed_session_cookies(session: requests.Session, cookie_header: str, domain: str = "") -> None:
    """将鉴权返回的 Cookie 字符串写入 Session jar，便于后续 Set-Cookie 增量合并。"""
    pairs = parse_cookie_header(cookie_header)
    if not pairs:
        return
    host = ""
    if domain:
        host = (urlparse(domain if "://" in domain else f"https://{domain}").hostname or "").strip()
    for name, value in pairs.items():
        session.cookies.set(name, value, domain=host or None, path="/")


def merge_session_cookies_into_headers(headers: Dict[str, str], session: requests.Session) -> None:
    """
    将 Session cookie jar（含前置用例 Set-Cookie）合并进 Cookie 请求头。
    jar 中同名键覆盖旧值，避免 581 仍带登录初态 Cookie 而查不到 580 刚写入的数据。
    """
    merged = parse_cookie_header(headers.get("Cookie") or headers.get("cookie") or "")
    for key, val in session.cookies.get_dict().items():
        if val is not None and str(val).strip():
            merged[str(key)] = str(val)
    for key in list(headers.keys()):
        if str(key).lower() == "cookie":
            del headers[key]
    if merged:
        headers["Cookie"] = format_cookie_header(merged)


def cookie_header_from_session(session: requests.Session) -> str:
    jar = session.cookies.get_dict()
    if jar:
        return format_cookie_header({str(k): str(v) for k, v in jar.items()})
    return ""
