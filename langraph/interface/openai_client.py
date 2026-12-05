"""OpenAI 客户端。只读环境变量，不依赖 Django。"""
from __future__ import annotations

import os
import threading

_lock = threading.Lock()
_client = None


def openai_sdk_base_url() -> str | None:
    base = (os.getenv('OPENAI_API_BASE') or '').strip().rstrip('/')
    return base or None


def _build_openai_client(*, api_key: str):
    from openai import OpenAI

    timeout = float(os.getenv('OPENAI_HTTP_TIMEOUT') or 120)
    max_retries = int(os.getenv('OPENAI_MAX_RETRIES') or 2)
    kwargs: dict = {
        'api_key': api_key,
        'timeout': timeout,
        'max_retries': max_retries,
    }
    base = openai_sdk_base_url()
    if base:
        kwargs['base_url'] = base
    return OpenAI(**kwargs)


def get_openai_client(*, api_key: str | None = None):
    """返回共享客户端。传入与环境变量不同的 api_key 时单独构造。"""
    default_key = (os.getenv('OPENAI_API_KEY') or '').strip()
    key = (api_key if api_key is not None else default_key).strip()
    if not key:
        raise ValueError('OPENAI_API_KEY is not configured')
    if api_key is not None and key != default_key:
        return _build_openai_client(api_key=key)

    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = _build_openai_client(api_key=key)
    return _client
