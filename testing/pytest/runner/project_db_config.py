# -*- coding: utf-8 -*-
"""项目数据库配置：保存校验、试连，以及执行时解析连接。"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, Optional

import pymysql

from runner.auth.secrets import resolve_secret_value
from runner.db import InterfaceProject, platform_db_config

_ENV_REF_RE = re.compile(r"^\$\{env:([A-Za-z_][A-Za-z0-9_]*)\}$")
_ENV_REF_SHORT_RE = re.compile(r"^env:([A-Za-z_][A-Za-z0-9_]*)$")


def _parse_db_config_raw(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _resolve_db_password(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        text = value.strip()
        if _ENV_REF_RE.match(text) or _ENV_REF_SHORT_RE.match(text):
            return str(resolve_secret_value(text, field_name="password") or "").strip()
    return str(resolve_secret_value(value, field_name="password") or "").strip()


def project_db_config_is_configured(project: Optional[InterfaceProject]) -> bool:
    if project is None:
        return False
    cfg = _parse_db_config_raw(getattr(project, "db_config", None))
    name = str(cfg.get("name") or "").strip()
    host = str(cfg.get("host") or "").strip()
    user = str(cfg.get("user") or "").strip()
    return bool(name and host and user)


def resolve_project_db_config(project: Optional[InterfaceProject]) -> Dict[str, object]:
    """优先使用项目 db_config；未配置时回退平台环境变量 DB_*。"""
    cfg = _parse_db_config_raw(getattr(project, "db_config", None) if project else None)
    host = str(cfg.get("host") or "").strip()
    if not project_db_config_is_configured(project):
        return platform_db_config()
    port_raw = cfg.get("port", 3306)
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        port = 3306
    password = ""
    if cfg.get("password") not in (None, ""):
        password = _resolve_db_password(cfg.get("password"))
    return {
        "engine": str(cfg.get("engine") or "mysql").strip().lower() or "mysql",
        "host": host,
        "port": port,
        "user": str(cfg.get("user") or os.environ.get("DB_USER", "root")).strip(),
        "password": password,
        "database": "",
        "charset": str(cfg.get("charset") or "utf8mb4").strip() or "utf8mb4",
    }


def parse_db_config_object(raw: str | None) -> dict[str, Any]:
    text = (raw or '').strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError('db_config 不是合法 JSON') from exc
    if not isinstance(parsed, dict):
        raise ValueError('db_config 须为 JSON 对象')
    return parsed


def _resolve_secret(value: Any, *, field_name: str) -> str:
    if value is None:
        return ''
    if not isinstance(value, str):
        return str(value)
    text = value.strip()
    match = _ENV_REF_RE.match(text) or _ENV_REF_SHORT_RE.match(text)
    if not match:
        return text
    import os

    var_name = match.group(1)
    resolved = (os.environ.get(var_name) or '').strip()
    if not resolved:
        raise ValueError(f'数据库配置字段「{field_name}」引用的环境变量 {var_name} 未设置')
    return resolved


def db_config_is_configured(cfg: dict[str, Any]) -> bool:
    name = str(cfg.get('name') or '').strip()
    host = str(cfg.get('host') or '').strip()
    user = str(cfg.get('user') or '').strip()
    return bool(name and host and user)


def normalize_db_config_incoming(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError('db_config 须为 JSON 对象')
    name = str(raw.get('name') or '').strip()
    host = str(raw.get('host') or '').strip()
    user = str(raw.get('user') or '').strip()
    if not name:
        raise ValueError('请填写连接名称')
    if not host:
        raise ValueError('请填写数据库主机')
    if not user:
        raise ValueError('请填写数据库用户名')
    port_raw = raw.get('port', 3306)
    try:
        port = int(port_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError('端口须为数字') from exc
    if port <= 0 or port > 65535:
        raise ValueError('端口范围不合法')
    return {
        'name': name,
        'engine': 'mysql',
        'host': host,
        'port': port,
        'user': user,
        'password': str(raw.get('password') or ''),
        'charset': str(raw.get('charset') or 'utf8mb4').strip() or 'utf8mb4',
    }


def merge_db_config_save(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_db_config_incoming(incoming)
    password = normalized.pop('password', '')
    pwd = password.strip() or str(existing.get('password') or '').strip()
    if not pwd:
        raise ValueError('请填写数据库密码')
    normalized['password'] = pwd
    return normalized


def merge_db_config_for_test(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_db_config_incoming(incoming)
    password = normalized.pop('password', '')
    if password.strip():
        normalized['password'] = password.strip()
    elif str(existing.get('password') or '').strip():
        normalized['password'] = str(existing.get('password') or '').strip()
    else:
        raise ValueError('请填写数据库密码后再测试连接')
    return normalized


def db_config_to_connection_dict(cfg: dict[str, Any]) -> dict[str, Any]:
    password = _resolve_secret(cfg.get('password', ''), field_name='password')
    return {
        'engine': 'mysql',
        'host': str(cfg.get('host') or '').strip(),
        'port': int(cfg.get('port') or 3306),
        'user': str(cfg.get('user') or '').strip(),
        'password': password,
        'charset': str(cfg.get('charset') or 'utf8mb4').strip() or 'utf8mb4',
    }


def test_db_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    conn_cfg = db_config_to_connection_dict(cfg)
    if not conn_cfg['host']:
        return False, '主机不能为空'
    started = time.time()
    conn = None
    try:
        conn = pymysql.connect(
            host=conn_cfg['host'],
            port=int(conn_cfg['port']),
            user=conn_cfg['user'],
            password=conn_cfg['password'],
            charset=conn_cfg['charset'],
            connect_timeout=8,
            read_timeout=8,
            write_timeout=8,
        )
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
            cur.fetchone()
        elapsed_ms = int((time.time() - started) * 1000)
        return True, f'连接成功（{elapsed_ms} ms）'
    except Exception as exc:
        return False, f'连接失败：{exc}'
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def serialize_db_config_for_api(raw: str | None) -> dict[str, Any]:
    cfg = parse_db_config_object(raw)
    if not cfg:
        return {}
    out = dict(cfg)
    out.pop('database', None)
    out.pop('save_password', None)
    if out.get('password'):
        out['password'] = ''
        out['has_saved_password'] = True
    else:
        out['has_saved_password'] = False
    return out

