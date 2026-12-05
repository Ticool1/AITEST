import json
import logging
from collections.abc import Generator
from datetime import datetime, timezone

from django.conf import settings
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import JsonResponse, StreamingHttpResponse
from rest_framework.decorators import api_view, permission_classes, renderer_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from backend.apps.accounts.lark_messages import attach_lark_material
from langraph.interface.agents import generate_interface_assistant_reply
from ..debug_runner import RunnerError, stream_platform_debug_runs
from runner.body_type import DEFAULT_BODY_TYPE
from ..case_identity import case_draft_identity_key
from ..case_schema import extract_case_json_block, normalize_case_item, pick_case_row_for_batch_save
from ..case_title import replace_case_json_block
from ..conversation_stream import stream_conversation_send
from ..conversation_turn import finalize_assistant_reply, prepare_conversation_turn
from ..interface_permissions import (
    cases_queryset,
    conversations_queryset,
    filter_owned_case_ids,
    get_case_by_id,
    get_conversation_by_id,
    get_project_by_id,
    is_platform_admin,
    projects_queryset,
)
from ..models import (
    InterfaceCaseRunLog,
    InterfaceProject,
    InterfaceTestCase,
    InterfaceTestConversation,
    InterfaceTestMessage,
)
from ..renderers import ServerSentEventsRenderer

from .support import _actor_display

DEFAULT_PROJECT_REQUEST_HEADERS = (
    '{\n'
    '  "authorization": "Bearer {{token}}",\n'
    '  "Content-Type": "application/json"\n'
    '}'
)

def _project_updated_by_label(p: InterfaceProject):
    """操作人列：优先最后操作者记录，兼容未写入操作人的旧数据（回退创建者）。"""
    stored = (p.updated_by_username or '').strip()
    if stored:
        return stored[:150]
    try:
        if p.user_id:
            live = _actor_display(p.user)
            if live:
                return live
    except Exception:
        pass
    return (p.updated_by_username or '')[:150]

def _scope_title(project_name: str, system_name: str) -> str:
    return _conversation_title(f'{project_name}-{system_name}')

def _rename_project_scope(
    old_name: str,
    old_system_name: str,
    new_name: str,
    new_system_name: str,
) -> dict[str, int]:
    """共享项目改名或改系统名时，同步全站对话标题与用例 project_name/system_name。"""
    old_name = (old_name or '').strip()
    old_system_name = (old_system_name or '').strip()
    new_name = (new_name or '').strip()
    new_system_name = (new_system_name or '').strip()
    if not old_name or not old_system_name:
        return {'conversations': 0, 'cases': 0}
    if old_name == new_name and old_system_name == new_system_name:
        return {'conversations': 0, 'cases': 0}

    old_title = _scope_title(old_name, old_system_name)
    new_title = _scope_title(new_name, new_system_name)

    conv_qs = InterfaceTestConversation.objects.filter(
        Q(project_name=old_name, system_name=old_system_name)
        | Q(title=old_title)
        | Q(project_name='', system_name='', title=old_title)
    )
    conv_count = conv_qs.update(
        project_name=new_name,
        system_name=new_system_name,
        title=new_title,
    )

    case_count = InterfaceTestCase.objects.filter(
        project_name=old_name,
        system_name=old_system_name,
    ).update(project_name=new_name, system_name=new_system_name)

    return {'conversations': conv_count, 'cases': case_count}

def _project_dict(p: InterfaceProject):
    from runner.auth.login_config import auth_flow_step_count
    from runner.project_db_config import (
        db_config_is_configured,
        parse_db_config_object,
        serialize_db_config_for_api,
    )

    status_map = dict(InterfaceProject.STATUS_CHOICES)
    step_count = auth_flow_step_count(p)
    return {
        'id': p.id,
        'name': p.name,
        'system_name': p.system_name,
        'status': p.status,
        'status_display': status_map.get(p.status, p.status),
        'domain': p.domain,
        'token_login_url': p.token_login_url,
        'token_login_method': p.token_login_method or 'POST',
        'token_login_params': p.token_login_params,
        'token_extract_jsonpath': p.token_extract_jsonpath,
        'auth_type': _display_auth_type(getattr(p, 'auth_type', None)),
        'auth_config': getattr(p, 'auth_config', None) or '',
        'auth_step_count': step_count,
        'request_headers': p.request_headers,
        'db_config': serialize_db_config_for_api(getattr(p, 'db_config', None) or ''),
        'db_configured': db_config_is_configured(parse_db_config_object(getattr(p, 'db_config', None) or '')),
        'case_count': int(getattr(p, 'case_count', 0) or 0),
        'functional_case_count': 0,
        'perf_script_count': 0,
        'updated_by_username': _project_updated_by_label(p),
        'updated_at': p.updated_at,
    }

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def project_list(request):
    qs = projects_queryset()
    q = (request.query_params.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(system_name__icontains=q) | Q(domain__icontains=q))
    st = (request.query_params.get('status') or '').strip()
    if st in {'active', 'inactive'}:
        qs = qs.filter(status=st)
    qs = qs.select_related('user')
    case_count_subq = (
        InterfaceTestCase.objects.filter(
            project_name=OuterRef('name'),
            system_name=OuterRef('system_name'),
        )
        .values('project_name')
        .annotate(cnt=Count('id'))
        .values('cnt')[:1]
    )
    qs = qs.annotate(
        case_count=Coalesce(Subquery(case_count_subq, output_field=IntegerField()), 0),
    )
    return Response({'items': [_project_dict(x) for x in qs.order_by('-created_at', '-id')]})

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def project_create(request):
    name = (request.data.get('name') or '').strip()
    if not name:
        return Response({'message': '项目名称不能为空'}, status=400)
    system_name = (request.data.get('system_name') or '').strip()
    if not system_name:
        return Response({'message': '系统名称不能为空'}, status=400)
    domain = (request.data.get('domain') or '').strip()
    if not domain:
        return Response({'message': '域名不能为空'}, status=400)
    status_val = (request.data.get('status') or 'active').strip()
    if status_val not in {'active', 'inactive'}:
        return Response({'message': '状态不合法'}, status=400)
    p = InterfaceProject.objects.create(
        user=request.user,
        name=name,
        system_name=system_name,
        status=status_val,
        domain=domain,
        request_headers=(request.data.get('request_headers') or DEFAULT_PROJECT_REQUEST_HEADERS).strip(),
        updated_by_username=_actor_display(request.user),
    )
    return Response(_project_dict(p))

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def project_update(request, project_id):
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    name = (request.data.get('name') or '').strip()
    if not name:
        return Response({'message': '项目名称不能为空'}, status=400)
    status_val = (request.data.get('status') or p.status).strip()
    if status_val not in {'active', 'inactive'}:
        return Response({'message': '状态不合法'}, status=400)
    system_name = (request.data.get('system_name') or '').strip()
    if not system_name:
        return Response({'message': '系统名称不能为空'}, status=400)
    domain = (request.data.get('domain') or '').strip()
    if not domain:
        return Response({'message': '域名不能为空'}, status=400)
    old_name = p.name
    old_system_name = p.system_name
    p.name = name
    p.system_name = system_name
    p.status = status_val
    p.domain = domain
    p.updated_by_username = _actor_display(request.user)
    p.save()
    scope_renamed = _rename_project_scope(old_name, old_system_name, name, system_name)
    payload = _project_dict(p)
    payload['scope_renamed'] = scope_renamed
    payload['scope_changed'] = old_name != name or old_system_name != system_name
    return Response(payload)

_TOKEN_METHODS = frozenset({'GET', 'POST', 'PUT', 'PATCH', 'DELETE'})

_AUTH_TYPES = frozenset({'none', 'json_token', 'wms_sso'})

def _display_auth_type(raw: str | None) -> str:
    t = (raw or '').strip().lower()
    if t in _AUTH_TYPES:
        return t
    if t == 'auto' or not t:
        return 'json_token'
    return 'json_token'

def _parse_auth_type(raw: str | None) -> str:
    t = (raw or 'json_token').strip().lower()
    if t == 'auto':
        return 'json_token'
    return t

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def project_token_config(request, project_id):
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    url = (request.data.get('token_login_url') or '').strip()
    extract = (request.data.get('token_extract_jsonpath') or '').strip()
    if not url:
        return Response({'message': '完整URL不能为空'}, status=400)
    if not extract:
        return Response({'message': '提取Token(JsonPath)不能为空'}, status=400)
    method = (request.data.get('token_login_method') or 'POST').strip().upper()
    if method not in _TOKEN_METHODS:
        return Response({'message': '请求方法不合法'}, status=400)
    params = (request.data.get('token_login_params') or '').strip()
    if method == 'GET':
        params = ''
    p.token_login_url = url
    p.token_login_method = method
    p.token_login_params = params
    p.token_extract_jsonpath = extract
    p.updated_by_username = _actor_display(request.user)
    p.save()
    from ..project_token_cache import invalidate_project_token

    invalidate_project_token(p.id)
    return Response(_project_dict(p))

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def project_auth_config(request, project_id):
    """统一保存鉴权类型、扩展配置与 JSON Token 字段（支持多步 login_flow）。"""
    from runner.auth.login_config import (
        AuthLoginFlowError,
        build_flow_from_legacy,
        merge_login_flow_into_auth_config,
        normalize_login_flow_payload,
        parse_auth_config_object,
        sync_legacy_fields_from_flow,
    )

    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)

    auth_type = _parse_auth_type(request.data.get('auth_type'))
    if auth_type not in _AUTH_TYPES:
        return Response({'message': '鉴权类型不合法'}, status=400)

    auth_config_raw = (request.data.get('auth_config') or '').strip()
    login_steps = request.data.get('login_steps')
    multi_step = bool(request.data.get('multi_step'))
    output_token = str(request.data.get('output_token') or 'token').strip() or 'token'
    share_session = request.data.get('share_session')
    if share_session is None:
        share_session = True

    base_cfg = parse_auth_config_object(auth_config_raw if auth_type == 'wms_sso' else (auth_config_raw or p.auth_config or ''))

    if auth_type == 'json_token':
        try:
            if multi_step:
                if not isinstance(login_steps, list) or not login_steps:
                    return Response({'message': '多步登录至少配置 1 个步骤'}, status=400)
                flow = normalize_login_flow_payload(
                    login_steps,
                    output_token=output_token,
                    share_session=bool(share_session),
                )
            else:
                if isinstance(login_steps, list) and login_steps:
                    flow = normalize_login_flow_payload(
                        login_steps,
                        output_token=output_token,
                        share_session=bool(share_session),
                    )
                else:
                    url = (request.data.get('token_login_url') or p.token_login_url or '').strip()
                    extract = (request.data.get('token_extract_jsonpath') or p.token_extract_jsonpath or '').strip()
                    if not url:
                        return Response({'message': 'JSON Token 鉴权需填写完整 URL'}, status=400)
                    if not extract:
                        return Response({'message': 'JSON Token 鉴权需填写 extract 配置'}, status=400)
                    method = (request.data.get('token_login_method') or p.token_login_method or 'POST').strip().upper()
                    if method not in _TOKEN_METHODS:
                        return Response({'message': '请求方法不合法'}, status=400)
                    params = (request.data.get('token_login_params') or '').strip()
                    if method == 'GET':
                        params = ''
                    p.token_login_url = url
                    p.token_login_method = method
                    p.token_login_params = params
                    p.token_extract_jsonpath = extract
                    flow = build_flow_from_legacy(p, output_token=output_token)
                    if not flow:
                        return Response({'message': '无法构建登录流配置'}, status=400)
            merged_cfg = merge_login_flow_into_auth_config(base_cfg, flow)
            sync_legacy_fields_from_flow(p, flow)
            auth_config_raw = json.dumps(merged_cfg, ensure_ascii=False)
        except AuthLoginFlowError as exc:
            return Response({'message': str(exc)}, status=400)
    elif auth_type == 'wms_sso':
        if not auth_config_raw and not base_cfg:
            return Response({'message': 'WMS SSO 需填写 auth_config（username/password 等）'}, status=400)
        p.token_login_url = ''
        p.token_login_params = ''
        p.token_extract_jsonpath = ''
        auth_config_raw = json.dumps(base_cfg, ensure_ascii=False) if base_cfg else auth_config_raw
    elif auth_type == 'none':
        p.token_login_url = ''
        p.token_login_params = ''
        p.token_extract_jsonpath = ''
        if base_cfg and 'login_flow' in base_cfg:
            base_cfg.pop('login_flow', None)
            auth_config_raw = json.dumps(base_cfg, ensure_ascii=False)

    if auth_config_raw and auth_type != 'json_token':
        try:
            parsed = json.loads(auth_config_raw)
            if not isinstance(parsed, dict):
                return Response({'message': 'auth_config 须为 JSON 对象'}, status=400)
        except json.JSONDecodeError:
            return Response({'message': 'auth_config 不是合法 JSON'}, status=400)

    p.auth_type = auth_type
    p.auth_config = auth_config_raw if auth_type != 'none' or auth_config_raw else ''
    p.updated_by_username = _actor_display(request.user)
    p.save()

    from ..project_token_cache import invalidate_project_token

    invalidate_project_token(p.id)
    return Response(_project_dict(p))

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def project_auth_dry_run(request, project_id):
    """试跑项目鉴权（多步/单步），返回步骤日志与 token 预览。"""
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    auth_type = _parse_auth_type(getattr(p, 'auth_type', None))
    if auth_type != 'json_token':
        return Response({'message': '仅 JSON Token 鉴权支持试跑'}, status=400)
    from runner.auth.login_config import project_has_json_token_login
    from ..debug_runner import RunnerError, refresh_project_auth

    if not project_has_json_token_login(p):
        return Response({'message': '请先保存鉴权配置'}, status=400)
    try:
        data = refresh_project_auth(p.id, dry_run=True)
    except RunnerError as exc:
        return Response({'message': str(exc)}, status=502)
    return Response({
        'ok': True,
        'token_preview': data.get('token_preview') or data.get('token') or '',
        'steps': data.get('steps') or [],
        'headers': data.get('headers') or {},
    })

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def project_request_headers(request, project_id):
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    raw = (request.data.get('request_headers') or '').strip()
    if raw:
        from ..headers_kv import normalize_headers_input
        try:
            raw = normalize_headers_input(raw)
        except ValueError as exc:
            return Response({'message': str(exc)}, status=400)
    p.request_headers = raw
    p.updated_by_username = _actor_display(request.user)
    p.save()
    return Response(_project_dict(p))

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def project_db_config(request, project_id):
    from runner.project_db_config import merge_db_config_save, parse_db_config_object

    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    incoming = request.data.get('db_config')
    if incoming is None:
        incoming = request.data
    if not isinstance(incoming, dict):
        return Response({'message': 'db_config 须为 JSON 对象'}, status=400)
    try:
        existing = parse_db_config_object(getattr(p, 'db_config', None) or '')
        merged = merge_db_config_save(existing, incoming)
        p.db_config = json.dumps(merged, ensure_ascii=False)
    except ValueError as exc:
        return Response({'message': str(exc)}, status=400)
    p.updated_by_username = _actor_display(request.user)
    p.save()
    return Response(_project_dict(p))

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def project_db_config_test(request, project_id):
    from runner.project_db_config import merge_db_config_for_test, parse_db_config_object, test_db_connection

    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    incoming = request.data.get('db_config')
    if incoming is None:
        incoming = request.data
    if not isinstance(incoming, dict):
        return Response({'message': 'db_config 须为 JSON 对象'}, status=400)
    try:
        existing = parse_db_config_object(getattr(p, 'db_config', None) or '')
        cfg = merge_db_config_for_test(existing, incoming)
        ok, message = test_db_connection(cfg)
    except ValueError as exc:
        return Response({'ok': False, 'message': str(exc)}, status=400)
    if not ok:
        return Response({'ok': False, 'message': message}, status=400)
    return Response({'ok': True, 'message': message})

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def project_resolved_request_headers(request, project_id):
    """查看已保存请求头经鉴权解析后的实际值（强制刷新 token/cookie 并更新缓存）。"""
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    if not (p.request_headers or '').strip():
        return Response({'message': '请先保存请求头配置后再查看'}, status=400)
    from ..project_token_cache import fetch_resolved_request_headers

    try:
        payload = fetch_resolved_request_headers(p, force_refresh=True)
    except ValueError as exc:
        return Response({'message': str(exc)}, status=400)
    return Response(payload)

@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def project_delete(request, project_id):
    p = get_project_by_id(project_id)
    if not p:
        return Response({'message': '项目不存在'}, status=404)
    p.delete()
    return Response({'ok': True})
