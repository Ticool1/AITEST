"""在 Django 进程内执行接口用例调试、鉴权和占位符解析。"""
from __future__ import annotations

import json
import queue
import threading
from typing import Any, Generator


class RunnerError(Exception):
    def __init__(self, message: str, status_code: int | None = None, detail: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


def refresh_project_auth(
    project_id: int,
    *,
    force_refresh: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    from runner.auth import invalidate_project_auth, resolve_project_auth
    from runner.db import PlatformCaseRepository
    from runner.headers import build_project_headers

    repo = PlatformCaseRepository()
    try:
        project = repo.fetch_project_by_id(int(project_id))
        if project is None:
            raise RunnerError('项目不存在', status_code=404)
        if force_refresh:
            invalidate_project_auth(int(project_id))
        result = resolve_project_auth(
            project,
            force_refresh=force_refresh or dry_run,
            dry_run=dry_run,
        )
        if result.error:
            raise RunnerError(result.error, status_code=400)
        headers = build_project_headers(
            project.request_headers,
            token=result.token,
            cookie=result.cookie,
            auth_vars=result.extra.get('auth_vars'),
        )
        payload: dict[str, Any] = {
            'project_id': int(project_id),
            'auth_type': project.auth_type,
            'token': result.token,
            'cookie': result.cookie,
            'headers': headers,
            'from_cache': result.from_cache,
        }
        auth_vars = result.extra.get('auth_vars')
        if isinstance(auth_vars, dict) and auth_vars:
            payload['auth_vars'] = auth_vars
        if dry_run and result.extra.get('steps'):
            payload['steps'] = result.extra.get('steps')
            if result.token:
                preview = (
                    f'{result.token[:4]}...{result.token[-4:]}'
                    if len(result.token) > 8
                    else '***'
                )
                payload['token_preview'] = preview
                payload['token'] = preview
        return payload
    finally:
        repo.close()


def resolve_placeholders(value: Any) -> Any:
    from runner.builtin_placeholders import resolve_builtin_placeholders

    return resolve_builtin_placeholders(value)


def stream_platform_debug_runs(payload: dict[str, Any]) -> Generator[bytes, None, None]:
    from runner.execute import PlatformCaseRunner

    case_ids = [int(item) for item in payload.get('case_ids') or []]
    env = str(payload.get('env') or 'test')
    execution_id = str(payload.get('execution_id') or '')
    options = payload.get('options') if isinstance(payload.get('options'), dict) else {}
    events: queue.Queue = queue.Queue()

    def worker() -> None:
        try:
            runner = PlatformCaseRunner()
            for evt in runner.run_stream(
                case_ids=case_ids,
                env=env,
                execution_id=execution_id,
                stop_on_failure=bool(options.get('stop_on_failure', False)),
                include_skipped=bool(options.get('include_skipped', False)),
            ):
                events.put(evt)
        except Exception as exc:
            events.put({
                'type': 'error',
                'execution_id': execution_id,
                'message': str(exc),
                'code': 'RUNNER',
            })
        finally:
            events.put(None)

    threading.Thread(target=worker, daemon=True).start()
    while True:
        evt = events.get()
        if evt is None:
            break
        yield f'data: {json.dumps(evt, ensure_ascii=False)}\n\n'.encode('utf-8')
