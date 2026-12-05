"""用例探针：按项目域名/请求头真实请求接口，供断言生成与响应摘要展示。"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings

from common.http_client import HttpClient

from .headers_parse import parse_request_headers
from .models import InterfaceProject
from .project_token_cache import (
    apply_auth_placeholders,
    headers_need_auth,
    invalidate_project_token,
    parse_request_params,
    resolve_project_token,
)
from .response_summary import summarize_response_body
from .user_message_headers import _has_auth_header, merge_probe_headers

logger = logging.getLogger(__name__)

_SSO_LOGIN_MARKERS = (
    '神州金库',
    '/reg/sso/loginSubmit',
    'login_usercode',
    'sso-login',
)


def _is_sso_login_page(text: str) -> bool:
    sample = (text or '')[:12000]
    if not sample:
        return False
    lower = sample.lower()
    if '<!doctype html' not in lower and '<html' not in lower:
        return False
    return any(marker in sample for marker in _SSO_LOGIN_MARKERS)


def _probe_auth_failed(result: ProbeResult) -> bool:
    return result.status_code == 401 or _is_sso_login_page(result.response_text)


def _finalize_probe_result(result: ProbeResult) -> ProbeResult:
    """SSO 登录页常返回 HTTP 200，需标记为鉴权失败而非成功探针。"""
    if not _is_sso_login_page(result.response_text):
        return result
    err = '鉴权失效：接口返回登录页（神州金库），请检查项目管理中的鉴权配置与请求头'
    summary = summarize_response_body(
        result.status_code,
        result.response_body,
        probe_error=err,
    )
    return ProbeResult(
        ok=False,
        status_code=result.status_code,
        summary=summary,
        error=err,
        response_body=result.response_body,
        response_text=result.response_text,
    )


@dataclass
class ProbeResult:
    ok: bool
    status_code: int
    summary: dict[str, Any]
    error: str = ''
    response_body: Any = field(default=None, repr=False)
    response_text: str = ''


def find_active_project(
    _user,
    project_name: str,
    system_name: str,
) -> InterfaceProject | None:
    """按项目名+系统名查找启用中的共享项目（_user 保留兼容调用方，不参与过滤）。"""
    return (
        InterfaceProject.objects.filter(
            name=project_name.strip(),
            system_name=system_name.strip(),
            status='active',
        )
        .order_by('-updated_at')
        .first()
    )


def _build_absolute_url(domain: str, url: str) -> str:
    path = (url or '').strip()
    if path.startswith('http://') or path.startswith('https://'):
        return path
    base = (domain or '').strip().rstrip('/')
    if not base:
        raise ValueError('项目未配置域名')
    if not base.startswith('http'):
        base = f'https://{base}'
    if not path.startswith('/'):
        path = '/' + path
    return urljoin(base + '/', path.lstrip('/'))


from runner.body_type import apply_body_type_headers
from .headers_kv import overlay_headers, parse_headers_kv
from runner.wms_stdapi_sign import build_http_extra_with_stdapi_sign, parse_stdapi_gateway_config


def _execute_http(
    method: str,
    full_url: str,
    params: Any,
    headers: dict[str, str],
    timeout: int,
    *,
    body_type: str = 'json',
    stdapi_gateway_config: dict[str, str] | None = None,
) -> requests.Response:
    extra = build_http_extra_with_stdapi_sign(
        full_url,
        method,
        body_type,
        params,
        headers,
        stdapi_gateway_config=stdapi_gateway_config,
    )
    client = HttpClient(timeout=timeout)
    return client.request(
        method.upper(),
        full_url,
        return_response=True,
        headers=headers,
        **extra,
    )


def _case_headers_dict(draft: dict[str, Any]) -> dict[str, str]:
    raw = draft.get('caseRequestHeaders') or draft.get('case_request_headers') or ''
    if isinstance(raw, dict):
        return overlay_headers({}, raw)
    if str(raw).strip():
        try:
            return overlay_headers({}, parse_headers_kv(str(raw)))
        except ValueError:
            return {}
    return {}


def _merge_case_headers(
    base: dict[str, str],
    draft: dict[str, Any],
) -> dict[str, str]:
    return overlay_headers(base, _case_headers_dict(draft))


def _apply_case_body_headers(
    headers: dict[str, str],
    draft: dict[str, Any],
    body_type: str,
    method: str,
    params: Any,
) -> tuple[dict[str, str], str]:
    from runner.body_type import resolve_effective_body_type

    extra = _case_headers_dict(draft)
    merged = _merge_case_headers(headers, draft)
    effective_bt = resolve_effective_body_type(body_type, merged, extra)
    apply_body_type_headers(merged, effective_bt)
    _apply_probe_default_headers(merged, method, body_type=effective_bt, params=params)
    return merged, effective_bt


def _probe_http_once(
    *,
    method: str,
    full_url: str,
    params: Any,
    headers: dict[str, str],
    timeout: int,
    body_type: str = 'json',
    stdapi_gateway_config: dict[str, str] | None = None,
) -> ProbeResult:
    try:
        resp = _execute_http(
            method,
            full_url,
            params,
            headers,
            timeout,
            body_type=body_type,
            stdapi_gateway_config=stdapi_gateway_config,
        )
    except requests.RequestException as exc:
        err = str(exc)
        return ProbeResult(
            ok=False,
            status_code=0,
            summary=summarize_response_body(0, {'error': err}, probe_error=err),
            error=err,
        )

    raw_text = resp.text or ''
    try:
        body_json = resp.json()
    except Exception:
        body_json = {'_raw_text': raw_text}

    ok = 200 <= resp.status_code < 300
    err = '' if ok else f'HTTP {resp.status_code}'
    summary = summarize_response_body(resp.status_code, body_json, probe_error=err)
    return ProbeResult(
        ok=ok,
        status_code=resp.status_code,
        summary=summary,
        error=err,
        response_body=body_json,
        response_text=raw_text,
    )


def _build_probe_headers(
    project: InterfaceProject,
    *,
    user_headers: dict[str, str] | None,
) -> tuple[dict[str, str], bool, str]:
    """
    组装探针请求头。

    user_headers 非 None：优先用本轮 cURL/消息里的请求头；缺鉴权头时补项目公共鉴权头。
    user_headers 为 None：使用项目管理公共请求头，不读取历史对话。
    返回 (headers, need_token, error)。
    """
    try:
        project_headers = parse_request_headers(project.request_headers)
    except ValueError as exc:
        if user_headers is None:
            return {}, False, str(exc)
        project_headers = {}

    headers = merge_probe_headers(user_headers, project_headers)

    need_token = headers_need_auth(headers)
    if not need_token:
        return headers, False, ''

    token_res = resolve_project_token(project)
    if token_res.error:
        return headers, True, f'鉴权获取失败：{token_res.error}'
    if not token_res.token and not token_res.cookie and not token_res.auth_vars:
        return (
            headers,
            True,
            '请求头含鉴权占位符，但未配置鉴权或未获取到会话变量；'
            '请在项目管理中配置鉴权',
        )
    return (
        apply_auth_placeholders(
            headers,
            token=token_res.token,
            cookie=token_res.cookie,
            auth_vars=token_res.auth_vars,
        ),
        True,
        '',
    )


def _apply_probe_default_headers(
    headers: dict[str, str],
    method: str,
    *,
    body_type: str = 'json',
    params: Any = None,
) -> None:
    del params  # 保留签名兼容；是否 form 仅看项目是否显式配置 Content-Type
    from runner.body_type import BODY_TYPE_FORM_DATA, BODY_TYPE_NONE, normalize_body_type

    bt = normalize_body_type(body_type)
    skip_default_content_type = bt in {BODY_TYPE_NONE, BODY_TYPE_FORM_DATA}
    if method in {'POST', 'PUT', 'PATCH'}:
        from .headers_parse import apply_default_request_headers

        merged = apply_default_request_headers(headers)
        if skip_default_content_type:
            for key in list(merged.keys()):
                if str(key).lower() == 'content-type':
                    del merged[key]
        headers.clear()
        headers.update(merged)
    else:
        headers.setdefault('Accept', 'application/json, text/plain, */*')


def _probe_http_for_prepared_draft(
    project: InterfaceProject,
    draft: dict[str, Any],
    *,
    user_headers: dict[str, str] | None = None,
    probe_origin: str | None = None,
) -> ProbeResult:
    """在已完成参数化后执行单次 HTTP 探针（不处理 preCase）。"""
    timeout = int(getattr(settings, 'CASE_PROBE_TIMEOUT', 20))
    method = (draft.get('method') or 'GET').strip().upper()
    url_path = (draft.get('url') or '').strip()
    from runner.body_type import normalize_body_type

    body_type = normalize_body_type(draft.get('bodyType') or draft.get('body_type'))
    params = parse_request_params(draft.get('requestParams') or draft.get('request_params'))
    if body_type == 'text' and isinstance(draft.get('requestParams'), str):
        raw = draft.get('requestParams')
        if raw and not str(raw).strip().startswith(('{', '[')):
            params = raw

    headers, need_token, header_err = _build_probe_headers(project, user_headers=user_headers)
    if header_err:
        return ProbeResult(
            ok=False,
            status_code=0,
            summary={'status': 0, 'probe_error': header_err},
            error=header_err,
        )

    requested_body_type = body_type
    headers, body_type = _apply_case_body_headers(
        headers, draft, requested_body_type, method, params
    )

    try:
        base = (probe_origin or project.domain or '').strip()
        full_url = _build_absolute_url(base, url_path)
    except ValueError as exc:
        err = str(exc)
        return ProbeResult(
            ok=False,
            status_code=0,
            summary={'status': 0, 'probe_error': err},
            error=err,
        )

    stdapi_gateway_config = parse_stdapi_gateway_config(getattr(project, 'auth_config', None))
    active_user_headers = user_headers
    result = _probe_http_once(
        method=method,
        full_url=full_url,
        params=params,
        headers=headers,
        timeout=timeout,
        body_type=body_type,
        stdapi_gateway_config=stdapi_gateway_config,
    )

    if (
        active_user_headers
        and _has_auth_header(active_user_headers)
        and _probe_auth_failed(result)
    ):
        logger.info(
            '探针 cURL 鉴权失效（401 或 SSO 登录页），回退项目公共请求头 project_id=%s',
            project.id,
        )
        fallback_headers, need_token, header_err = _build_probe_headers(
            project,
            user_headers=None,
        )
        if not header_err:
            fallback_headers, body_type = _apply_case_body_headers(
                fallback_headers, draft, requested_body_type, method, params
            )
            result = _probe_http_once(
                method=method,
                full_url=full_url,
                params=params,
                headers=fallback_headers,
                timeout=timeout,
                body_type=body_type,
                stdapi_gateway_config=stdapi_gateway_config,
            )
            headers = fallback_headers
            active_user_headers = None

    if (
        need_token
        and _probe_auth_failed(result)
        and getattr(settings, 'CASE_PROBE_TOKEN_RETRY_ON_401', True)
    ):
        logger.info('探针鉴权失效，清除缓存并重新登录 project_id=%s', project.id)
        invalidate_project_token(project.id)
        token_res = resolve_project_token(project, force_refresh=True)
        if token_res.token or token_res.cookie:
            headers, _, header_err = _build_probe_headers(
                project,
                user_headers=active_user_headers,
            )
            if header_err:
                return ProbeResult(
                    ok=False,
                    status_code=0,
                    summary={'status': 0, 'probe_error': header_err},
                    error=header_err,
                )
            headers, body_type = _apply_case_body_headers(
                headers, draft, requested_body_type, method, params
            )
            result = _probe_http_once(
                method=method,
                full_url=full_url,
                params=params,
                headers=headers,
                timeout=timeout,
                body_type=body_type,
                stdapi_gateway_config=stdapi_gateway_config,
            )

    return _finalize_probe_result(result)


def probe_case_draft(
    project: InterfaceProject,
    draft: dict[str, Any],
    *,
    user=None,
    user_headers: dict[str, str] | None = None,
    probe_origin: str | None = None,
) -> ProbeResult:
    from .case_probe_deps import materialize_draft_for_probe

    def _runner(d: dict[str, Any]) -> ProbeResult:
        return _probe_http_for_prepared_draft(
            project,
            d,
            user_headers=user_headers,
            probe_origin=probe_origin,
        )

    working, prep_err = materialize_draft_for_probe(
        project,
        user,
        draft,
        probe_runner=_runner,
    )
    if prep_err:
        return ProbeResult(
            ok=False,
            status_code=0,
            summary={'status': 0, 'probe_error': prep_err},
            error=prep_err,
        )

    return _probe_http_for_prepared_draft(
        project,
        working,
        user_headers=user_headers,
        probe_origin=probe_origin,
    )


def should_run_case_probe(project_name: str, system_name: str, project: InterfaceProject | None) -> bool:
    if not getattr(settings, 'CASE_PROBE_ENABLED', True):
        return False
    if not (project_name or '').strip() or not (system_name or '').strip():
        return False
    if not project or not (project.domain or '').strip():
        return False
    return True
