# -*- coding: utf-8 -*-
from runner.db import InterfaceProject
from runner.project_db_config import (
    project_db_config_is_configured,
    resolve_project_db_config,
)


def _project(**kwargs):
    base = dict(
        id=1,
        user_id=1,
        name="P",
        system_name="S",
        domain="https://example.com",
        auth_type="json_token",
        auth_config=None,
        request_headers=None,
        db_config=None,
        token_login_url=None,
        token_login_method="POST",
        token_login_params=None,
        token_extract_jsonpath=None,
        status="active",
    )
    base.update(kwargs)
    return InterfaceProject(**base)


def test_resolve_project_db_config_uses_project_settings(monkeypatch):
    monkeypatch.delenv("DB_NAME", raising=False)
    project = _project(
        db_config='{"name":"正式环境","host":"10.0.0.8","port":3307,"user":"app","password":"pwd"}',
    )
    cfg = resolve_project_db_config(project)
    assert cfg["host"] == "10.0.0.8"
    assert cfg["port"] == 3307
    assert cfg["user"] == "app"
    assert cfg["password"] == "pwd"
    assert cfg["database"] == ""
    assert project_db_config_is_configured(project)


def test_resolve_project_db_config_fallback_env(monkeypatch):
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_NAME", "platform_db")
    project = _project(db_config="")
    cfg = resolve_project_db_config(project)
    assert cfg["host"] == "127.0.0.1"
    assert cfg["database"] == "platform_db"
    assert not project_db_config_is_configured(project)
