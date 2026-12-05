"""登录流的保存与校验。执行请求在 login_flow.py。不依赖 Django。"""
from __future__ import annotations

import json
from typing import Any

MAX_LOGIN_STEPS = 5
LOGIN_FLOW_VERSION = 1
_TOKEN_METHODS = frozenset({'GET', 'POST', 'PUT', 'PATCH', 'DELETE'})
_BODY_TYPES = frozenset({'none', 'json', 'form-urlencoded', 'form-data', 'text'})


class AuthLoginFlowError(ValueError):
    pass


def _parse_json_object(raw: str, *, field: str) -> dict[str, Any]:
    text = (raw or '').strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AuthLoginFlowError(f'{field} 不是合法 JSON') from exc
    if not isinstance(parsed, dict):
        raise AuthLoginFlowError(f'{field} 须为 JSON 对象')
    return parsed


def parse_auth_config_object(raw: str) -> dict[str, Any]:
    if not (raw or '').strip():
        return {}
    return _parse_json_object(raw, field='auth_config')


def _normalize_extract(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, val in raw.items():
        name = str(key).strip()
        path = str(val or '').strip().lstrip('$.')
        if name and path:
            out[name] = path
    return out


def normalize_login_step(raw: dict[str, Any], *, index: int) -> dict[str, Any]:
    url = str(raw.get('url') or '').strip()
    if not url:
        raise AuthLoginFlowError(f'步骤 {index} 缺少 URL')
    method = str(raw.get('method') or 'POST').strip().upper()
    if method not in _TOKEN_METHODS:
        raise AuthLoginFlowError(f'步骤 {index} 请求方法不合法')
    body_type = str(raw.get('body_type') or raw.get('bodyType') or 'json').strip().lower()
    if body_type not in _BODY_TYPES:
        raise AuthLoginFlowError(f'步骤 {index} body_type 不合法')
    if method == 'GET':
        body_type = 'none'
    params = raw.get('params')
    if params is None:
        params = raw.get('request_params') or raw.get('requestParams') or {}
    if isinstance(params, str):
        params = _parse_json_object(params, field=f'步骤 {index} params') if params.strip() else {}
    elif not isinstance(params, (dict, list)):
        params = {}
    headers = raw.get('headers') or {}
    if isinstance(headers, str):
        headers = _parse_json_object(headers, field=f'步骤 {index} headers') if headers.strip() else {}
    elif not isinstance(headers, dict):
        headers = {}
    assert_rules = raw.get('assert') or {}
    if isinstance(assert_rules, str):
        assert_rules = _parse_json_object(assert_rules, field=f'步骤 {index} assert') if assert_rules.strip() else {}
    elif not isinstance(assert_rules, dict):
        assert_rules = {}
    name = str(raw.get('name') or f'步骤{index}').strip() or f'步骤{index}'
    return {
        'name': name,
        'url': url,
        'method': method,
        'body_type': body_type,
        'params': params,
        'headers': {str(k): '' if v is None else str(v) for k, v in headers.items() if str(k).strip()},
        'extract': _normalize_extract(raw.get('extract')),
        'assert': assert_rules,
    }


def normalize_login_flow_payload(
    steps: list[dict[str, Any]],
    *,
    output_token: str = 'token',
    share_session: bool = True,
) -> dict[str, Any]:
    if not steps:
        raise AuthLoginFlowError('至少配置 1 个登录步骤')
    if len(steps) > MAX_LOGIN_STEPS:
        raise AuthLoginFlowError(f'登录步骤最多 {MAX_LOGIN_STEPS} 步')
    normalized = [normalize_login_step(step, index=i + 1) for i, step in enumerate(steps)]
    token_var = (output_token or 'token').strip() or 'token'
    has_token_extract = any(token_var in (s.get('extract') or {}) for s in normalized)
    if not has_token_extract:
        last_extract = normalized[-1].get('extract') or {}
        if not last_extract:
            raise AuthLoginFlowError(f'最后一步须配置 extract，且包含最终 Token 变量「{token_var}」')
    return {
        'version': LOGIN_FLOW_VERSION,
        'steps': normalized,
        'output': {'token': token_var},
        'share_session': bool(share_session),
    }


def merge_login_flow_into_auth_config(
    base_cfg: dict[str, Any],
    flow: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(base_cfg or {})
    merged['version'] = LOGIN_FLOW_VERSION
    merged['login_flow'] = {
        'steps': flow['steps'],
        'output': flow.get('output') or {'token': 'token'},
        'share_session': flow.get('share_session', True),
    }
    return merged


def sync_legacy_fields_from_flow(project: Any, flow: dict[str, Any]) -> None:
    steps = flow.get('steps') or []
    if not steps:
        return
    first = steps[0]
    project.token_login_url = str(first.get('url') or '').strip()
    project.token_login_method = str(first.get('method') or 'POST').strip().upper()
    params = first.get('params')
    if first.get('method') == 'GET':
        project.token_login_params = ''
    elif isinstance(params, (dict, list)):
        project.token_login_params = json.dumps(params, ensure_ascii=False)
    else:
        project.token_login_params = str(params or '')
    output_token = str((flow.get('output') or {}).get('token') or 'token').strip() or 'token'
    extract_path = ''
    for step in reversed(steps):
        step_extract = step.get('extract') or {}
        if output_token in step_extract:
            extract_path = step_extract[output_token]
            break
    if not extract_path:
        last_extract = (steps[-1].get('extract') or {})
        if last_extract:
            extract_path = next(iter(last_extract.values()))
    project.token_extract_jsonpath = extract_path


def build_flow_from_legacy(project: Any, *, output_token: str = 'token') -> dict[str, Any] | None:
    url = (project.token_login_url or '').strip()
    extract = (project.token_extract_jsonpath or '').strip()
    if not url or not extract:
        return None
    method = (project.token_login_method or 'POST').strip().upper()
    params_raw = project.token_login_params or ''
    params: Any = {}
    if params_raw.strip():
        try:
            params = json.loads(params_raw)
        except json.JSONDecodeError:
            params = {}
    body_type = 'none' if method == 'GET' else 'json'
    token_var = (output_token or 'token').strip() or 'token'
    return normalize_login_flow_payload(
        [
            {
                'name': '登录',
                'url': url,
                'method': method,
                'body_type': body_type,
                'params': params,
                'extract': {token_var: extract.lstrip('$.')},
            }
        ],
        output_token=token_var,
    )


def parse_login_flow_from_auth_config(auth_config_raw: str) -> dict[str, Any] | None:
    cfg = parse_auth_config_object(auth_config_raw)
    flow_raw = cfg.get('login_flow')
    if not isinstance(flow_raw, dict):
        return None
    steps = flow_raw.get('steps')
    if not isinstance(steps, list) or not steps:
        return None
    output_token = str((flow_raw.get('output') or {}).get('token') or 'token')
    share_session = flow_raw.get('share_session', True)
    return normalize_login_flow_payload(
        steps,
        output_token=output_token,
        share_session=bool(share_session),
    )


def project_has_json_token_login(project: Any) -> bool:
    if (project.token_login_url or '').strip():
        return True
    cfg = parse_auth_config_object(getattr(project, 'auth_config', None) or '')
    flow = cfg.get('login_flow')
    return isinstance(flow, dict) and isinstance(flow.get('steps'), list) and bool(flow.get('steps'))


def auth_flow_step_count(project: Any) -> int:
    cfg = parse_auth_config_object(getattr(project, 'auth_config', None) or '')
    flow = cfg.get('login_flow')
    if isinstance(flow, dict) and isinstance(flow.get('steps'), list) and flow.get('steps'):
        return min(len(flow['steps']), MAX_LOGIN_STEPS)
    if (project.token_login_url or '').strip():
        return 1
    return 0
