# -*- coding: utf-8 -*-
"""接口用例和项目的 MySQL 仓储。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from common.database import DatabaseManager
from common.logger import get_logger

logger = get_logger(__name__)


class InvalidPreCaseRefError(ValueError):
    """pre_case 非数据库主键 id 时抛出。"""


def parse_pre_case_refs(pre_case: Optional[str]) -> List[str]:
    """
    解析 pre_case：英文逗号分隔的 interface_case.id，如 "12" 或 "12,15"。
    """
    if not pre_case:
        return []
    refs: List[str] = []
    for token in str(pre_case).split(","):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit():
            raise InvalidPreCaseRefError(
                f"前置用例引用「{token}」无效，请改为数据库 id"
            )
        refs.append(token)
    return refs


def normalize_pre_case_ref(pre_case: Optional[str]) -> Optional[str]:
    """兼容：返回首个前置 id。"""
    refs = parse_pre_case_refs(pre_case)
    return refs[0] if refs else None


def case_key(case: "InterfaceTestCase") -> str:
    """拓扑节点键与 SSE case_id 均使用 str(数据库主键)。"""
    return str(case.id)


@dataclass
class InterfaceTestCase:
    id: int
    user_id: int
    project_name: str
    system_name: str
    title: str
    url: str
    method: str
    body_type: str = "json"
    request_params: Optional[str] = None
    case_request_headers: Optional[str] = None
    response_assert: Optional[str] = None
    extract_data: Optional[str] = None
    pre_case: Optional[str] = None
    pre_sql: Optional[str] = None
    post_sql: Optional[str] = None
    skipped: bool = False
    wait_seconds: int = 0


@dataclass
class InterfaceProject:
    id: int
    user_id: int
    name: str
    system_name: str
    domain: str
    auth_type: str
    auth_config: Optional[str]
    request_headers: Optional[str]
    token_login_url: Optional[str]
    token_login_method: str
    token_login_params: Optional[str]
    token_extract_jsonpath: Optional[str]
    status: str
    db_config: Optional[str] = None


def platform_db_config() -> Dict[str, object]:
    return {
        "engine": "mysql",
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", "3306")),
        "user": os.environ.get("DB_USER", "root"),
        "password": os.environ.get("DB_PASSWORD", ""),
        "database": os.environ.get("DB_NAME", ""),
        "charset": "utf8mb4",
    }


def _case_from_model(row) -> InterfaceTestCase:
    return InterfaceTestCase(
        id=int(row.id),
        user_id=int(row.user_id or 0),
        project_name=str(row.project_name or ""),
        system_name=str(row.system_name or ""),
        title=str(row.title or ""),
        url=str(row.url or ""),
        method=str(row.method or "GET").upper(),
        body_type=str(row.body_type or "json").strip().lower() or "json",
        request_params=row.request_params,
        case_request_headers=row.case_request_headers,
        response_assert=row.response_assert,
        extract_data=row.extract_data,
        pre_case=(str(row.pre_case).strip() if row.pre_case else None) or None,
        pre_sql=(str(row.pre_sql).strip() if row.pre_sql else None) or None,
        post_sql=(str(row.post_sql).strip() if row.post_sql else None) or None,
        skipped=bool(row.skipped),
        wait_seconds=int(row.wait_seconds or 0),
    )


def _project_from_model(row) -> InterfaceProject:
    return InterfaceProject(
        id=int(row.id or 0),
        user_id=int(row.user_id or 0),
        name=str(row.name or ""),
        system_name=str(row.system_name or ""),
        domain=str(row.domain or "").rstrip("/"),
        auth_type=str(row.auth_type or "auto").strip().lower() or "auto",
        auth_config=row.auth_config,
        request_headers=row.request_headers,
        db_config=row.db_config,
        token_login_url=row.token_login_url or None,
        token_login_method=str(row.token_login_method or "POST").upper(),
        token_extract_jsonpath=row.token_extract_jsonpath or None,
        status=str(row.status or "active").lower(),
    )


class PlatformCaseRepository:
    """通过 Django 模型读取用例和项目。表结构只定义在 backend.apps.interface.models。"""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self._db = db

    def _models(self):
        from backend.apps.interface.models import InterfaceProject as ProjectModel
        from backend.apps.interface.models import InterfaceTestCase as CaseModel

        return CaseModel, ProjectModel

    def fetch_cases_by_ids(self, case_ids: Sequence[int]) -> Dict[int, InterfaceTestCase]:
        if not case_ids:
            return {}
        CaseModel, _ProjectModel = self._models()
        rows = CaseModel.objects.filter(id__in=list(case_ids))
        return {int(row.id): _case_from_model(row) for row in rows}

    def fetch_case_by_pre_ref(
        self,
        user_id: int,
        project_name: str,
        system_name: str,
        pre_ref: str,
    ) -> Optional[InterfaceTestCase]:
        """pre_case 为数据库主键 id（纯数字）；非数字引用抛出 InvalidPreCaseRefError。"""
        pre_id_str = normalize_pre_case_ref(pre_ref)
        if not pre_id_str:
            return None
        pre_id = int(pre_id_str)
        found = self.fetch_cases_by_ids([pre_id])
        row = found.get(pre_id)
        if row is None:
            return None
        if (
            row.user_id == user_id
            and row.project_name == project_name
            and row.system_name == system_name
        ):
            return row
        return row

    def fetch_project(
        self,
        user_id: int,
        project_name: str,
        system_name: str,
    ) -> Optional[InterfaceProject]:
        """同名系统下取最近更新的启用项目。配置全站共享，不按用例 user_id 隔离。"""
        del user_id
        _CaseModel, ProjectModel = self._models()
        base = ProjectModel.objects.filter(name=project_name, system_name=system_name)
        row = base.filter(status__iexact="active").order_by("-updated_at", "-id").first()
        if row is None:
            row = base.order_by("-updated_at", "-id").first()
        return _project_from_model(row) if row else None

    def fetch_project_by_id(self, project_id: int) -> Optional[InterfaceProject]:
        _CaseModel, ProjectModel = self._models()
        row = ProjectModel.objects.filter(id=int(project_id)).first()
        return _project_from_model(row) if row else None

    def fetch_all_runnable_cases(self, include_skipped: bool = False) -> List[InterfaceTestCase]:
        """项目为启用状态的用例。默认不含已跳过的用例。"""
        CaseModel, ProjectModel = self._models()
        active = ProjectModel.objects.filter(status__iexact="active").values_list("name", "system_name")
        query = None
        for name, system_name in active:
            clause = {"project_name": name, "system_name": system_name}
            from django.db.models import Q

            piece = Q(**clause)
            query = piece if query is None else query | piece
        if query is None:
            return []
        rows = CaseModel.objects.filter(query)
        if not include_skipped:
            rows = rows.filter(skipped=False)
        rows = rows.order_by("project_name", "system_name", "id")
        return [_case_from_model(row) for row in rows]

    def close(self) -> None:
        if self._db:
            self._db.close()
