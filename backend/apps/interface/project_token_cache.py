"""项目鉴权获取（探针用）：调用进程内执行器。"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.core.cache import cache

from runner.builtin_placeholders import resolve_builtin_placeholders
from runner.auth.login_config import project_has_json_token_login
from .models import InterfaceProject

logger = logging.getLogger(__name__)

_AUTH_PLACEHOLDER_RE = re.compile(
    r'\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}|\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}',
)
_TOKEN_PLACEHOLDER_RE = re.compile(r'\{\{[^{}]+\}\}|\$\{[^{}]+\}')
_CACHE_KEY_PREFIX = 'interface:project_token:'
_AUTH_TYPES = frozenset({'none', 'json_token', 'wms_sso'})


@dataclass
class TokenResolveResult:
    token: str
    cookie: str = ''
    error: str = ''
    from_cache: bool = False
    auth_vars: dict[str, str] = field(default_factory=dict)


def headers_need_token(headers: dict[str, str]) -> bool:
    for value in headers.values():
        if _TOKEN_PLACEHOLDER_RE.search(value or ''):
            return True
    return False


def headers_need_auth(headers: dict[str, str]) -> bool:
    for value in headers.values():
        if _AUTH_PLACEHOLDER_RE.search(value or ''):
            return True
    return False


def _normalize_auth_vars(auth_vars: dict[str, Any] | None) -> dict[str, str]:
    if not auth_vars:
        return {}
    out: dict[str, str] = {}
    for key, val in auth_vars.items():
        name = str(key).strip()
        if not name or val is None:
            continue
        text = str(val).strip()
        if text:
            out[name] = text
    return out


def _effective_auth_type(project: InterfaceProject) -> str:
    raw = (getattr(project, 'auth_type', None) or '').strip().lower()
    if raw in _AUTH_TYPES:
        return raw
    if raw == 'auto' or not raw:
        if (project.token_login_url or '').strip():
            return 'json_token'
        return 'none'
    return 'json_token'


def _engine_configured() -> bool:
    return True


def _cache_key(project_id: int) -> str:
    return f'{_CACHE_KEY_PREFIX}{project_id}'


def _cache_ttl() -> int:
    return max(60, int(getattr(settings, 'CASE_PROBE_TOKEN_CACHE_TTL', 3500)))


def _safe_cache_get(key: str):
    try:
        return cache.get(key)
    except Exception as exc:
        logger.warning('Token 缓存读取失败，跳过缓存: %s', exc)
        return None


def _safe_cache_set(key: str, value: dict[str, str], ttl: int) -> None:
    try:
        cache.set(key, value, ttl)
    except Exception as exc:
        logger.warning('Token 缓存写入失败: %s', exc)


def _safe_cache_delete(key: str) -> None:
    try:
        cache.delete(key)
    except Exception as exc:
        logger.warning('Token 缓存清除失败: %s', exc)


def invalidate_project_token(project_id: int) -> None:
    _safe_cache_delete(_cache_key(project_id))
    if _engine_configured():
        try:
            from .debug_runner import refresh_project_auth

            refresh_project_auth(project_id, force_refresh=True)
        except Exception as exc:
            logger.info('引擎鉴权缓存清除失败 project_id=%s: %s', project_id, exc)
    logger.info('已清除项目鉴权缓存 project_id=%s', project_id)


def _expand_date_exprs(value: Any) -> Any:
    if _engine_configured():
        try:
            from .debug_runner import RunnerError, resolve_placeholders

            return resolve_placeholders(value)
        except RunnerError as exc:
            logger.warning('引擎占位符解析失败，回退本地: %s', exc)
    return resolve_builtin_placeholders(value)


def parse_request_params(raw: Any) -> Any:
    if raw is None or raw == '':
        return {}
    if isinstance(raw, (dict, list)):
        return _expand_date_exprs(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}
        try:
            return _expand_date_exprs(json.loads(stripped))
        except json.JSONDecodeError:
            return {}
    return {}


def _jsonpath_simple(data: Any, expr: str) -> Any:
    path = (expr or '').strip().lstrip('$.').strip()
    if not path:
        return None
    cur: Any = data
    for part in path.replace('[', '.').replace(']', '').split('.'):
        part = part.strip()
        if not part:
            continue
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def _resolve_via_engine(project: InterfaceProject, *, force_refresh: bool) -> TokenResolveResult:
    from .debug_runner import RunnerError, refresh_project_auth

    try:
        data = refresh_project_auth(project.id, force_refresh=force_refresh)
    except RunnerError as exc:
        return TokenResolveResult(token='', error=str(exc))
    token = str(data.get('token') or '').strip()
    cookie = str(data.get('cookie') or '').strip()
    auth_vars = _normalize_auth_vars(data.get('auth_vars') if isinstance(data.get('auth_vars'), dict) else None)
    if not token and not cookie and not auth_vars:
        return TokenResolveResult(token='', error='引擎鉴权未返回 token 或 cookie')
    return TokenResolveResult(
        token=token,
        cookie=cookie,
        auth_vars=auth_vars,
        from_cache=bool(data.get('from_cache')),
    )


def resolve_project_token(project: InterfaceProject, *, force_refresh: bool = False) -> TokenResolveResult:
    """获取项目鉴权：统一委托执行引擎（WMS SSO / JSON Token）。"""
    auth_type = _effective_auth_type(project)
    if auth_type == 'none':
        return TokenResolveResult(token='', error='')

    if not _engine_configured():
        return TokenResolveResult(
            token='',
            error='项目鉴权执行器不可用',
        )

    if auth_type == 'json_token' and not project_has_json_token_login(project):
        return TokenResolveResult(token='', error='JSON Token 鉴权未配置登录 URL')

    if not force_refresh:
        cached = _safe_cache_get(_cache_key(project.id))
        if isinstance(cached, dict):
            token = str(cached.get('token') or '').strip()
            cookie = str(cached.get('cookie') or '').strip()
            auth_vars = _normalize_auth_vars(cached.get('auth_vars') if isinstance(cached.get('auth_vars'), dict) else None)
            if token or cookie or auth_vars:
                logger.info('探针使用缓存鉴权 project_id=%s', project.id)
                return TokenResolveResult(token=token, cookie=cookie, auth_vars=auth_vars, from_cache=True)

    result = _resolve_via_engine(project, force_refresh=force_refresh)
    if result.error or not (result.token or result.cookie or result.auth_vars):
        return result

    _safe_cache_set(
        _cache_key(project.id),
        {'token': result.token, 'cookie': result.cookie, 'auth_vars': result.auth_vars},
        _cache_ttl(),
    )
    return result


_COOKIE_PATTERN = re.compile(r'\{\{cookie\}\}|\$\{cookie\}|\{\{COOKIE\}\}', re.I)
_TOKEN_PATTERN = re.compile(r'\{\{token\}\}|\$\{token\}|\{\{TOKEN\}\}', re.I)
# Bearer 与鉴权占位符之间无空格时，替换后会粘连，先规范为 Bearer {{var}}
_BEARER_AUTH_VAR_PREFIX_RE = re.compile(
    r'Bearer\s*(\{\{[a-zA-Z_][a-zA-Z0-9_]*\}\}|\$\{[a-zA-Z_][a-zA-Z0-9_]*\})',
    re.I,
)


def _normalize_auth_placeholder_text(text: str) -> str:
    return _BEARER_AUTH_VAR_PREFIX_RE.sub(r'Bearer \1', text or '')


def _fix_glued_bearer_jwt(text: str) -> str:
    """Bearer 与 JWT(eyJ) 粘连时补空格，如 BearereyJ... → Bearer eyJ..."""
    if not text:
        return text
    return re.sub(r'^Bearer(?=eyJ)', 'Bearer ', text, flags=re.I)


def _replace_custom_auth_vars(text: str, auth_vars: dict[str, str]) -> str:
    if not auth_vars:
        return text

    def repl(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2) or ''
        if name.lower() in {'token', 'cookie'}:
            return match.group(0)
        val = auth_vars.get(name)
        if val is not None and str(val).strip():
            return str(val)
        return match.group(0)

    return _AUTH_PLACEHOLDER_RE.sub(repl, text)


def apply_auth_placeholders(
    headers: dict[str, str],
    *,
    token: str = '',
    cookie: str = '',
    auth_vars: dict[str, str] | None = None,
) -> dict[str, str]:
    vars_map = _normalize_auth_vars(auth_vars)
    if not token and not cookie and not vars_map:
        return dict(headers)
    out: dict[str, str] = {}
    for k, v in headers.items():
        text = _normalize_auth_placeholder_text(v or '')
        if token:
            text = _TOKEN_PATTERN.sub(token, text)
        if cookie:
            text = _COOKIE_PATTERN.sub(cookie, text)
        text = _replace_custom_auth_vars(text, vars_map)
        text = _fix_glued_bearer_jwt(text)
        out[k] = text
    return out


def apply_token_placeholders(headers: dict[str, str], token: str) -> dict[str, str]:
    return apply_auth_placeholders(headers, token=token)


def fetch_resolved_request_headers(project: InterfaceProject, *, force_refresh: bool = True) -> dict[str, Any]:
    """
    基于数据库已保存的 request_headers 解析鉴权占位符，返回实际会发出的请求头。
    force_refresh=True 时清除缓存并重新登录，再写回平台与引擎缓存。
    """
    from .headers_parse import parse_request_headers

    raw = (project.request_headers or '').strip()
    if not raw:
        raise ValueError('请先保存请求头配置')
    parsed = parse_request_headers(raw)

    if _engine_configured():
        from .debug_runner import RunnerError, refresh_project_auth

        try:
            data = refresh_project_auth(project.id, force_refresh=force_refresh)
        except RunnerError as exc:
            raise ValueError(str(exc)) from exc
        token = str(data.get('token') or '').strip()
        cookie = str(data.get('cookie') or '').strip()
        auth_vars = _normalize_auth_vars(data.get('auth_vars') if isinstance(data.get('auth_vars'), dict) else None)
        # 始终用平台侧已保存模板 + 鉴权变量解析，避免引擎旧版 headers 粘连 Bearer
        headers = apply_auth_placeholders(parsed, token=token, cookie=cookie, auth_vars=auth_vars)
        if token or cookie or auth_vars:
            _safe_cache_set(
                _cache_key(project.id),
                {'token': token, 'cookie': cookie, 'auth_vars': auth_vars},
                _cache_ttl(),
            )
        from .headers_parse import apply_default_request_headers

        return {
            'headers': apply_default_request_headers(headers),
            'token': token,
            'cookie': cookie,
            'from_cache': False if force_refresh else bool(data.get('from_cache')),
            'auth_type': str(data.get('auth_type') or _effective_auth_type(project)),
        }

    if force_refresh:
        _safe_cache_delete(_cache_key(project.id))
    token_res = resolve_project_token(project, force_refresh=force_refresh)
    if token_res.error and headers_need_auth(parsed):
        raise ValueError(f'鉴权获取失败：{token_res.error}')
    headers = apply_auth_placeholders(
        parsed,
        token=token_res.token,
        cookie=token_res.cookie,
        auth_vars=token_res.auth_vars,
    )
    from .headers_parse import apply_default_request_headers

    return {
        'headers': apply_default_request_headers(headers),
        'token': token_res.token,
        'cookie': token_res.cookie,
        'from_cache': token_res.from_cache,
        'auth_type': _effective_auth_type(project),
    }
