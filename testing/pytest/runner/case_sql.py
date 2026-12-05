# -*- coding: utf-8 -*-
"""用例前置/后置 SQL（项目 db_config 或平台默认库）。"""
from __future__ import annotations

from typing import Optional

from common.database import DatabaseManager
from common.logger import get_logger
from runner.db import InterfaceProject, platform_db_config
from runner.project_db_config import project_db_config_is_configured, resolve_project_db_config

logger = get_logger(__name__)


def run_case_sql(
    sql: str,
    *,
    label: str = "SQL",
    project: Optional[InterfaceProject] = None,
) -> None:
    text = (sql or "").strip()
    if not text:
        return
    cfg = resolve_project_db_config(project)
    if not project_db_config_is_configured(project) and not cfg.get("database"):
        raise RuntimeError(f"{label} 未配置项目数据库或 DB_NAME，无法执行")
    db = DatabaseManager(cfg)  # type: ignore[arg-type]
    try:
        lowered = text.lower()
        if lowered.startswith("select"):
            db.execute_query(text)
        else:
            db.update(text)
        logger.info("%s 执行成功", label)
    finally:
        db.close()
