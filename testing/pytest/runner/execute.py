# -*- coding: utf-8 -*-
"""PlatformCaseRunner：平台用例串行执行并产出 SSE 事件。"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Generator, List, Optional, Sequence

from common.logger import get_logger
from runner.case_run_core import run_platform_case_core
from runner.db import InterfaceProject, InterfaceTestCase, PlatformCaseRepository, case_key
from runner.project_session import DEFAULT_CASE_TIMEOUT, ProjectSession, normalize_url_path
from runner.sanitize import body_summary, mask_vars
from runner.topology import expand_with_dependencies, topological_sort_cases

logger = get_logger(__name__)

# 兼容旧 import 路径
__all__ = [
    "PlatformCaseRunner",
    "ProjectSession",
    "normalize_url_path",
    "DEFAULT_CASE_TIMEOUT",
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _project_key(c: InterfaceTestCase) -> tuple:
    return (c.project_name, c.system_name, c.user_id)


class PlatformCaseRunner:
    """通用平台用例执行器（不依赖 services/* 单项目封装）。"""

    def __init__(
        self,
        repository: Optional[PlatformCaseRepository] = None,
        case_timeout: Optional[int] = None,
    ):
        self._repo = repository
        self._case_timeout = case_timeout or DEFAULT_CASE_TIMEOUT
        self._owns_repo = repository is None

    def _get_repo(self) -> PlatformCaseRepository:
        if self._repo is None:
            self._repo = PlatformCaseRepository()
        return self._repo

    def run_stream(
        self,
        case_ids: Sequence[int],
        env: str = "test",
        execution_id: Optional[str] = None,
        stop_on_failure: bool = False,
        include_skipped: bool = False,
    ) -> Generator[Dict[str, Any], None, None]:
        execution_id = execution_id or str(uuid.uuid4())
        repo = self._get_repo()
        batch_start = time.time()
        stats = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}

        try:
            loaded = repo.fetch_cases_by_ids(case_ids)
            ordered_cases: List[InterfaceTestCase] = []
            for cid in case_ids:
                if cid not in loaded:
                    yield self._event(
                        execution_id,
                        "case_end",
                        db_id=cid,
                        case_id="",
                        status="error",
                        error_message=f"用例 id={cid} 不存在",
                        duration_ms=0,
                        index=len(ordered_cases) + 1,
                        total=len(case_ids),
                    )
                    stats["error"] += 1
                    continue
                ordered_cases.append(loaded[cid])

            yield self._event(
                execution_id,
                "run_start",
                total=len(case_ids),
                case_ids=list(case_ids),
                env=env,
            )

            if not ordered_cases:
                yield self._run_end(execution_id, stats, batch_start)
                return

            groups: Dict[tuple, List[InterfaceTestCase]] = defaultdict(list)
            for c in ordered_cases:
                groups[_project_key(c)].append(c)

            global_index = 0
            total_in_batch = len(ordered_cases)

            for pkey, group_cases in groups.items():
                project_name, system_name, user_id = pkey
                project = repo.fetch_project(user_id, project_name, system_name)
                if project is None:
                    for c in group_cases:
                        global_index += 1
                        yield self._event(
                            execution_id,
                            "case_end",
                            db_id=c.id,
                            case_id=case_key(c),
                            title=c.title,
                            status="error",
                            error_message="项目配置不存在",
                            duration_ms=0,
                            index=global_index,
                            total=total_in_batch,
                        )
                        stats["error"] += 1
                    continue

                if project.status == "inactive":
                    for c in group_cases:
                        global_index += 1
                        yield self._event(
                            execution_id,
                            "case_end",
                            db_id=c.id,
                            case_id=case_key(c),
                            title=c.title,
                            status="failed",
                            error_message="项目已停用",
                            duration_ms=0,
                            index=global_index,
                            total=total_in_batch,
                        )
                        stats["failed"] += 1
                        if stop_on_failure:
                            yield self._run_end(execution_id, stats, batch_start)
                            return
                    continue

                def fetch_predecessor(case: InterfaceTestCase, pre_case_id: str):
                    return repo.fetch_case_by_pre_ref(
                        case.user_id, case.project_name, case.system_name, pre_case_id
                    )

                expanded, expand_err = expand_with_dependencies(group_cases, fetch_predecessor)
                if expand_err:
                    yield self._event(
                        execution_id,
                        "error",
                        message=expand_err,
                        code="PRE_CASE_MISSING",
                    )
                    for c in group_cases:
                        global_index += 1
                        yield self._event(
                            execution_id,
                            "case_end",
                            db_id=c.id,
                            case_id=case_key(c),
                            title=c.title,
                            status="error",
                            error_message=expand_err,
                            duration_ms=0,
                            index=global_index,
                            total=total_in_batch,
                        )
                        stats["error"] += 1
                    continue

                order_index = {case_key(c): i for i, c in enumerate(group_cases)}
                sorted_cases, sort_err = topological_sort_cases(expanded, order_index)
                if sort_err:
                    yield self._event(
                        execution_id,
                        "error",
                        message=sort_err,
                        code="PRE_CASE_CYCLE",
                    )
                    for c in group_cases:
                        global_index += 1
                        yield self._event(
                            execution_id,
                            "case_end",
                            db_id=c.id,
                            case_id=case_key(c),
                            title=c.title,
                            status="error",
                            error_message=sort_err,
                            duration_ms=0,
                            index=global_index,
                            total=total_in_batch,
                        )
                        stats["error"] += 1
                    continue

                session = ProjectSession(project, self._case_timeout)
                try:
                    session.ensure_auth(force_refresh=True)
                except Exception as auth_exc:
                    err = f"项目鉴权失败（{project.name}/{project.system_name}）：{auth_exc}"
                    for c in group_cases:
                        global_index += 1
                        yield self._event(
                            execution_id,
                            "case_end",
                            db_id=c.id,
                            case_id=case_key(c),
                            title=c.title,
                            status="error",
                            error_message=err,
                            duration_ms=0,
                            index=global_index,
                            total=total_in_batch,
                        )
                        stats["error"] += 1
                    continue
                group_total = len(sorted_cases)

                for case in sorted_cases:
                    global_index += 1
                    stop = yield from self._execute_one_case(
                        execution_id=execution_id,
                        case=case,
                        session=session,
                        index=global_index,
                        total=group_total,
                        include_skipped=include_skipped,
                        stats=stats,
                    )
                    if stop:
                        yield self._run_end(execution_id, stats, batch_start)
                        return
                    if stop_on_failure and stats["failed"] > 0:
                        yield self._run_end(execution_id, stats, batch_start)
                        return

            yield self._run_end(execution_id, stats, batch_start)
        except Exception as e:
            logger.exception("平台批量调试致命错误: %s", e)
            yield self._event(
                execution_id,
                "error",
                message=str(e),
                code="RUNNER_FATAL",
            )
            yield self._run_end(execution_id, stats, batch_start)
        finally:
            if self._owns_repo and self._repo:
                try:
                    self._repo.close()
                except Exception:
                    pass

    def _execute_one_case(
        self,
        execution_id: str,
        case: InterfaceTestCase,
        session: ProjectSession,
        index: int,
        total: int,
        include_skipped: bool,
        stats: Dict[str, int],
    ) -> Generator[Dict[str, Any], None, bool]:
        """执行单条用例，yield 事件。返回 True 表示应停止后续（仅 skipped 路径不会）。"""
        case_start_ts = time.time()

        yield self._event(
            execution_id,
            "case_start",
            db_id=case.id,
            case_id=case_key(case),
            title=case.title,
            index=index,
            total=total,
        )

        if case.skipped and not include_skipped:
            yield self._event(
                execution_id,
                "case_skipped",
                db_id=case.id,
                case_id=case_key(case),
                reason="skipped=true",
            )
            stats["skipped"] += 1
            yield self._event(
                execution_id,
                "case_end",
                db_id=case.id,
                case_id=case_key(case),
                title=case.title,
                status="skipped",
                duration_ms=int((time.time() - case_start_ts) * 1000),
                index=index,
                total=total,
            )
            return False

        try:
            result = run_platform_case_core(case, session)

            yield self._event(
                execution_id,
                "request",
                db_id=case.id,
                case_id=case_key(case),
                method=result.method,
                url=result.full_url,
                headers=result.request_headers,
                body=body_summary(result.req_json),
            )

            yield self._event(
                execution_id,
                "response",
                db_id=case.id,
                case_id=case_key(case),
                status_code=result.status_code,
                duration_ms=result.duration_ms,
                body_preview=result.body_preview,
                body_len=result.body_len,
            )

            if not result.http_ok:
                stats["failed"] += 1
                yield self._event(
                    execution_id,
                    "case_end",
                    db_id=case.id,
                    case_id=case_key(case),
                    title=case.title,
                    status="failed",
                    error_message=f"HTTP 状态码 {result.status_code}",
                    duration_ms=int((time.time() - case_start_ts) * 1000),
                    index=index,
                    total=total,
                )
                return False

            if result.extracted:
                yield self._event(
                    execution_id,
                    "extract",
                    db_id=case.id,
                    case_id=case_key(case),
                    vars=mask_vars(result.extracted),
                )

            yield self._event(
                execution_id,
                "assert",
                db_id=case.id,
                case_id=case_key(case),
                passed=result.assert_passed,
                details=result.assert_details,
            )

            status = "passed" if result.assert_passed else "failed"
            if result.assert_passed:
                stats["passed"] += 1
            else:
                stats["failed"] += 1

            yield self._event(
                execution_id,
                "case_end",
                db_id=case.id,
                case_id=case_key(case),
                title=case.title,
                status=status,
                error_message=None if result.assert_passed else "断言未通过",
                details=result.assert_details if not result.assert_passed else None,
                duration_ms=int((time.time() - case_start_ts) * 1000),
                index=index,
                total=total,
            )
            return False

        except Exception as e:
            logger.exception("用例执行异常 id=%s: %s", case.id, e)
            stats["error"] += 1
            yield self._event(
                execution_id,
                "case_end",
                db_id=case.id,
                case_id=case_key(case),
                title=case.title,
                status="error",
                error_message=str(e),
                duration_ms=int((time.time() - case_start_ts) * 1000),
                index=index,
                total=total,
            )
            return False

    def _event(self, execution_id: str, event_type: str, **fields: Any) -> Dict[str, Any]:
        return {
            "execution_id": execution_id,
            "ts": _utc_now_iso(),
            "type": event_type,
            **fields,
        }

    def _run_end(
        self, execution_id: str, stats: Dict[str, int], batch_start: float
    ) -> Dict[str, Any]:
        return self._event(
            execution_id,
            "run_end",
            passed=stats["passed"],
            failed=stats["failed"],
            skipped=stats["skipped"],
            error=stats["error"],
            duration_ms=int((time.time() - batch_start) * 1000),
        )
