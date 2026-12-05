# -*- coding: utf-8 -*-
"""项目鉴权结果缓存（优先 Redis，回退进程内内存）。"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

_CACHE_PREFIX = "platform_auth:"
_DEFAULT_TTL = int(os.environ.get("PLATFORM_AUTH_CACHE_TTL", "3500"))

_mem_lock = threading.Lock()
_mem_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def _redis_url() -> str:
    return (
        os.environ.get("PLATFORM_AUTH_REDIS_URL")
        or os.environ.get("REDIS_URL")
        or ""
    ).strip()


def _cache_key(project_id: int) -> str:
    return f"{_CACHE_PREFIX}{project_id}"


def _redis_client():
    try:
        import redis  # type: ignore
    except ImportError:
        return None
    url = _redis_url()
    if not url:
        return None
    try:
        return redis.Redis.from_url(url, decode_responses=True)
    except Exception as exc:
        logger.warning("Redis 鉴权缓存不可用: %s", exc)
        return None


def get_cached_auth(project_id: int) -> Optional[Dict[str, Any]]:
    key = _cache_key(project_id)
    client = _redis_client()
    if client is not None:
        try:
            raw = client.get(key)
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
        except Exception as exc:
            logger.warning("读取 Redis 鉴权缓存失败: %s", exc)
    now = time.time()
    with _mem_lock:
        row = _mem_cache.get(key)
        if not row:
            return None
        expires_at, payload = row
        if expires_at <= now:
            _mem_cache.pop(key, None)
            return None
        return dict(payload)
    return None


def set_cached_auth(project_id: int, payload: Dict[str, Any], ttl: int | None = None) -> None:
    ttl = max(60, int(ttl or _DEFAULT_TTL))
    key = _cache_key(project_id)
    body = json.dumps(payload, ensure_ascii=False)
    client = _redis_client()
    if client is not None:
        try:
            client.setex(key, ttl, body)
            return
        except Exception as exc:
            logger.warning("写入 Redis 鉴权缓存失败: %s", exc)
    with _mem_lock:
        _mem_cache[key] = (time.time() + ttl, dict(payload))


def invalidate_cached_auth(project_id: int) -> None:
    key = _cache_key(project_id)
    client = _redis_client()
    if client is not None:
        try:
            client.delete(key)
        except Exception as exc:
            logger.warning("清除 Redis 鉴权缓存失败: %s", exc)
    with _mem_lock:
        _mem_cache.pop(key, None)
