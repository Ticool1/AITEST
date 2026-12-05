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

def _case_updated_by_label(c: InterfaceTestCase):
    """操作人列：优先历史记录，兼容未写入操作人的旧数据（回退创建者展示名）。"""
    stored = (c.updated_by_username or '').strip()
    if stored:
        return stored[:150]
    try:
        if c.user_id:
            live = _actor_display(c.user)
            if live:
                return live
    except Exception:
        pass
    return ''

def _case_dict(c: InterfaceTestCase) -> dict:
    return {
        'id': c.id,
        'project': c.project_name,
        'module': c.system_name,
        'moduleName': c.module_name or '',
        'debugStatus': c.debug_status or InterfaceTestCase.DEBUG_STATUS_PENDING,
        'title': c.title,
        'url': c.url,
        'method': c.method,
        'bodyType': c.body_type or DEFAULT_BODY_TYPE,
        'requestParams': c.request_params,
        'caseRequestHeaders': c.case_request_headers or '{}',
        'responseAssert': c.response_assert,
        'extractData': c.extract_data,
        'preCase': c.pre_case,
        'preSql': c.pre_sql or '',
        'postSql': c.post_sql or '',
        'skipped': c.skipped,
        'waitSeconds': c.wait_seconds,
        'conversationId': c.conversation_id,
        'updatedBy': _case_updated_by_label(c),
        'updatedAt': c.updated_at,
    }

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def case_list(request):
    qs = cases_queryset()
    scope = (request.query_params.get('scope') or 'mine').strip().lower()
    if scope != 'all':
        qs = qs.filter(user=request.user)
    q = (request.query_params.get('q') or '').strip()
    if q:
        id_q = Q()
        if q.isdigit():
            id_q = Q(id=int(q))
        qs = qs.filter(
            id_q
            | Q(title__icontains=q)
            | Q(url__icontains=q)
            | Q(project_name__icontains=q)
            | Q(system_name__icontains=q)
        )
    project = (request.query_params.get('project') or '').strip()
    if project:
        qs = qs.filter(project_name=project)
    system = (request.query_params.get('system') or request.query_params.get('module') or '').strip()
    if system:
        qs = qs.filter(system_name=system)
    module_name = (request.query_params.get('moduleName') or request.query_params.get('module_name') or '').strip()
    if module_name:
        qs = qs.filter(module_name=module_name)
    title = (request.query_params.get('title') or '').strip()
    if title:
        qs = qs.filter(title__icontains=title)
    url = (request.query_params.get('url') or '').strip()
    if url:
        qs = qs.filter(url__icontains=url)
    case_id = (request.query_params.get('caseId') or request.query_params.get('case_id') or '').strip()
    if case_id:
        if case_id.isdigit():
            qs = qs.filter(id=int(case_id))
        else:
            qs = qs.none()
    debug_status = (
        request.query_params.get('debugStatus') or request.query_params.get('debug_status') or ''
    ).strip()
    if debug_status in {
        InterfaceTestCase.DEBUG_STATUS_PENDING,
        InterfaceTestCase.DEBUG_STATUS_PASSED,
        InterfaceTestCase.DEBUG_STATUS_FAILED,
    }:
        qs = qs.filter(debug_status=debug_status)
    updated_by = (
        request.query_params.get('updatedBy') or request.query_params.get('updated_by') or ''
    ).strip()
    if updated_by:
        qs = qs.filter(updated_by_username__icontains=updated_by)
    total = qs.count()
    try:
        page = max(1, int(request.query_params.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        # 管理列表默认分页；对话侧匹配已存用例可传较大 page_size（上限 500）
        page_size = min(max(int(request.query_params.get('page_size', 50)), 1), 500)
    except (TypeError, ValueError):
        page_size = 50
    offset = (page - 1) * page_size
    rows = list(qs.select_related('user').order_by('-id')[offset : offset + page_size])
    payload: dict = {
        'items': [_case_dict(x) for x in rows],
        'total': total,
        'page': page,
        'page_size': page_size,
    }
    # 筛选项：当前 project+system 下的模块名（不受分页影响）
    if (request.query_params.get('include_facets') or '').strip() in {'1', 'true', 'yes'}:
        facet_qs = cases_queryset()
        if scope != 'all':
            facet_qs = facet_qs.filter(user=request.user)
        if project:
            facet_qs = facet_qs.filter(project_name=project)
        if system:
            facet_qs = facet_qs.filter(system_name=system)
        module_names = [
            m
            for m in facet_qs.exclude(module_name='')
            .order_by('module_name')
            .values_list('module_name', flat=True)
            .distinct()[:300]
            if (m or '').strip()
        ]
        payload['facets'] = {'module_names': module_names}
    return Response(payload)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def case_create(request):
    try:
        norm = normalize_case_item(request.data)
    except ValueError as e:
        return Response({'message': str(e)}, status=400)
    project_name = (request.data.get('project') or request.data.get('project_name') or '').strip()
    system_name = (
        (request.data.get('module') or request.data.get('system_name') or '')
        .strip()
    )
    if not project_name or not system_name:
        return Response({'message': '项目名称与系统名称不能为空'}, status=400)
    module_name = (request.data.get('moduleName') or request.data.get('module_name') or '').strip()
    row = InterfaceTestCase.objects.create(
        user=request.user,
        project_name=project_name,
        system_name=system_name,
        module_name=module_name[:128],
        title=norm['title'],
        url=norm['url'],
        method=norm['method'],
        body_type=norm['body_type'],
        request_params=norm['request_params'],
        case_request_headers=norm['case_request_headers'],
        response_assert=norm['response_assert'],
        extract_data=norm['extract_data'],
        pre_case=norm['pre_case'],
        pre_sql=norm['pre_sql'],
        post_sql=norm['post_sql'],
        skipped=norm['skipped'],
        wait_seconds=norm['wait_seconds'],
        debug_status=InterfaceTestCase.DEBUG_STATUS_PENDING,
        updated_by_username=_actor_display(request.user),
    )
    return Response(_case_dict(row))

@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def case_update(request, case_pk):
    row = get_case_by_id(request.user, case_pk)
    if not row:
        return Response({'message': '用例不存在'}, status=404)
    try:
        norm = normalize_case_item(request.data)
    except ValueError as e:
        return Response({'message': str(e)}, status=400)
    project_name = (request.data.get('project') or row.project_name).strip()
    system_name = (request.data.get('module') or request.data.get('system_name') or row.system_name).strip()
    if 'moduleName' in request.data or 'module_name' in request.data:
        module_name = (request.data.get('moduleName') or request.data.get('module_name') or '').strip()
    else:
        module_name = row.module_name
    row.project_name = project_name
    row.system_name = system_name
    row.module_name = module_name[:128]
    row.title = norm['title']
    row.url = norm['url']
    row.method = norm['method']
    row.body_type = norm['body_type']
    row.request_params = norm['request_params']
    row.case_request_headers = norm['case_request_headers']
    row.response_assert = norm['response_assert']
    row.extract_data = norm['extract_data']
    row.pre_case = norm['pre_case']
    row.pre_sql = norm['pre_sql']
    row.post_sql = norm['post_sql']
    row.skipped = norm['skipped']
    row.wait_seconds = norm['wait_seconds']
    row.updated_by_username = _actor_display(request.user)
    row.save()
    return Response(_case_dict(row))

@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def case_delete(request, case_pk):
    row = get_case_by_id(request.user, case_pk)
    if not row:
        return Response({'message': '用例不存在'}, status=404)
    row.delete()
    return Response({'ok': True})

def _case_draft_key(row: dict) -> str:
    return case_draft_identity_key(
        method=str(row.get('method') or 'GET'),
        url=str(row.get('url') or ''),
        title=str(row.get('title') or ''),
        case_request_headers=row.get('caseRequestHeaders') or row.get('case_request_headers'),
        request_params=row.get('requestParams') or row.get('request_params'),
        body_type=str(row.get('bodyType') or row.get('body_type') or 'json'),
    )

def _embed_saved_case_ids_in_conversation(
    conversation: InterfaceTestConversation | None,
    saved_rows: list[dict],
) -> None:
    """批量保存后，将 caseId 写回会话内 assistant 消息的 case-json，便于刷新后识别已入库记录。"""
    if not conversation or not saved_rows:
        return
    id_by_key: dict[str, int] = {}
    for row in saved_rows:
        pk = row.get('id')
        if not pk:
            continue
        id_by_key[_case_draft_key(row)] = int(pk)

    msgs = (
        InterfaceTestMessage.objects.filter(conversation=conversation, role='assistant')
        .order_by('-id')[:100]
    )
    for msg in msgs:
        data = extract_case_json_block(msg.content or '')
        if not data or not isinstance(data.get('cases'), list):
            continue
        cases = [dict(c) for c in data['cases'] if isinstance(c, dict)]
        if not cases:
            continue
        changed = False
        for case in cases:
            key = _case_draft_key(case)
            new_id = id_by_key.get(key)
            if not new_id:
                continue
            existing = case.get('caseId') or case.get('case_id')
            if existing is not None and str(existing).strip() != '':
                try:
                    if int(existing) == new_id:
                        continue
                except (TypeError, ValueError):
                    pass
            case['caseId'] = new_id
            case.pop('case_id', None)
            changed = True
        if changed:
            msg.content = replace_case_json_block(msg.content, cases)
            msg.save(update_fields=['content'])

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def case_batch_save(request):
    conversation_id = request.data.get('conversation_id')
    raw_cases = request.data.get('cases')
    if not isinstance(raw_cases, list) or not raw_cases:
        return Response({'message': 'cases 不能为空'}, status=400)
    conversation = None
    project_name = (request.data.get('project_name') or '').strip()
    system_name = (request.data.get('system_name') or request.data.get('module_name') or '').strip()
    if conversation_id:
        conversation = get_conversation_by_id(request.user, conversation_id)
        if not conversation:
            return Response({'message': '会话不存在'}, status=404)
        pn, sn = _conversation_scope(conversation)
        project_name = project_name or pn
        system_name = system_name or sn
    if not project_name or not system_name:
        return Response({'message': '缺少项目名称或系统名称，请先创建并选择对话'}, status=400)
    default_module_name = ''
    if conversation:
        default_module_name = (conversation.case_module_name or '').strip()
    # 用例归属当前操作者，与列表 scope=mine（request.user）及对话内「已保存」态一致
    case_owner = request.user
    saved = []
    errors = []
    for idx, raw in enumerate(raw_cases):
        if not isinstance(raw, dict):
            errors.append({'index': idx, 'message': '用例项必须是对象'})
            continue
        try:
            norm = normalize_case_item(raw)
        except ValueError as e:
            errors.append({'index': idx, 'message': str(e)})
            continue
        if conversation:
            from ..user_message_headers import (
                extract_conversation_probe_context,
                extract_probe_headers_for_url,
            )
            from runner.wms_stdapi_sign import enrich_stdapi_case_headers_for_save

            try:
                existing_headers = json.loads(norm.get('case_request_headers') or '{}')
            except json.JSONDecodeError:
                existing_headers = {}
            if not isinstance(existing_headers, dict):
                existing_headers = {}
            probe_headers = extract_probe_headers_for_url(conversation, norm['url'])
            merged_headers = {**existing_headers, **probe_headers}
            if '/stdapi' in (norm.get('url') or ''):
                _, conv_probe = extract_conversation_probe_context(conversation)
                merged_headers = enrich_stdapi_case_headers_for_save(
                    norm['url'], merged_headers, conv_probe
                )
            norm['case_request_headers'] = json.dumps(merged_headers, ensure_ascii=False)
        raw_case_id = raw.get('case_id') or raw.get('caseId')
        case_pk = None
        if raw_case_id is not None and raw_case_id != '':
            try:
                case_pk = int(raw_case_id)
            except (TypeError, ValueError):
                errors.append({'index': idx, 'message': 'case_id 无效'})
                continue
        row = pick_case_row_for_batch_save(
            case_pk=case_pk,
            project_name=project_name,
            system_name=system_name,
            norm=norm,
            conversation_id=conversation.id if conversation else None,
            get_by_id=lambda pk: get_case_by_id(case_owner, pk),
            model=InterfaceTestCase,
        )
        if case_pk and not row:
            errors.append({'index': idx, 'message': f'用例 {case_pk} 不存在'})
            continue
        if row and (row.project_name != project_name or row.system_name != system_name):
            errors.append({'index': idx, 'message': f'用例 {row.id} 不属于当前项目/系统'})
            continue
        if row:
            if conversation:
                row.conversation = conversation
            row.title = norm['title']
            row.url = norm['url']
            row.method = norm['method']
            row.body_type = norm['body_type']
            row.request_params = norm['request_params']
            row.response_assert = norm['response_assert']
            row.extract_data = norm['extract_data']
            row.pre_case = norm['pre_case']
            if 'caseRequestHeaders' in raw or 'case_request_headers' in raw:
                row.case_request_headers = norm['case_request_headers']
            if 'preSql' in raw or 'pre_sql' in raw:
                row.pre_sql = norm['pre_sql']
            if 'postSql' in raw or 'post_sql' in raw:
                row.post_sql = norm['post_sql']
            if 'skipped' in raw:
                row.skipped = norm['skipped']
            if 'waitSeconds' in raw or 'wait_seconds' in raw:
                row.wait_seconds = norm['wait_seconds']
            row.updated_by_username = _actor_display(request.user)
            row.save()
            saved.append({**_case_dict(row), 'created': False})
            continue
        obj = InterfaceTestCase.objects.create(
            user=case_owner,
            conversation=conversation,
            project_name=project_name,
            system_name=system_name,
            module_name=default_module_name,
            title=norm['title'],
            url=norm['url'],
            method=norm['method'],
            body_type=norm['body_type'],
            request_params=norm['request_params'],
            case_request_headers=norm['case_request_headers'],
            response_assert=norm['response_assert'],
            extract_data=norm['extract_data'],
            pre_case=norm['pre_case'],
            pre_sql=norm['pre_sql'],
            post_sql=norm['post_sql'],
            skipped=norm['skipped'],
            wait_seconds=norm['wait_seconds'],
            debug_status=InterfaceTestCase.DEBUG_STATUS_PENDING,
            updated_by_username=_actor_display(request.user),
        )
        saved.append({**_case_dict(obj), 'created': True})
    if not saved and errors:
        return Response({'message': errors[0]['message'], 'errors': errors}, status=400)
    if conversation and saved:
        _embed_saved_case_ids_in_conversation(conversation, saved)
    return Response({
        'saved': saved,
        'errors': errors,
        'project_name': project_name,
        'system_name': system_name,
    })

def _parse_case_id_list(raw) -> list[int]:
    if not isinstance(raw, list):
        return []
    out: list[int] = []
    for item in raw:
        try:
            pk = int(item)
        except (TypeError, ValueError):
            continue
        if pk > 0:
            out.append(pk)
    return out

def _sse_error_chunk(message: str, execution_id: str = '') -> bytes:
    evt = {
        'type': 'error',
        'execution_id': execution_id,
        'ts': datetime.now(timezone.utc).isoformat(),
        'message': message,
    }
    return f'data: {json.dumps(evt, ensure_ascii=False)}\n\n'.encode('utf-8')

def _safe_engine_sse_stream(payload: dict) -> Generator[bytes, None, None]:
    """在当前进程执行调试，失败时写入 SSE error 事件。"""
    execution_id = str(payload.get('execution_id') or '')
    hint = {
        'type': 'log',
        'execution_id': execution_id,
        'message': '[平台] 开始调试用例',
    }
    yield f'data: {json.dumps(hint, ensure_ascii=False)}\n\n'.encode()
    try:
        yield from stream_platform_debug_runs(payload)
    except RunnerError as exc:
        yield _sse_error_chunk(str(exc), execution_id)
    except Exception:
        logger.exception('批量调试异常')
        yield _sse_error_chunk('批量调试异常，请查看 Django 日志。', execution_id)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def case_debug_status_batch(request):
    """批量更新用例调试状态（批量调试完成后由前端回写），并记录运行日志供按日通过率统计。"""
    items = request.data.get('items')
    if not isinstance(items, list):
        return Response({'message': 'items 必须为数组'}, status=400)
    allowed = {
        InterfaceTestCase.DEBUG_STATUS_PENDING,
        InterfaceTestCase.DEBUG_STATUS_PASSED,
        InterfaceTestCase.DEBUG_STATUS_FAILED,
    }
    updated = 0
    run_logs: list[InterfaceCaseRunLog] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        try:
            pk = int(raw.get('id') or raw.get('case_id'))
        except (TypeError, ValueError):
            continue
        status = str(raw.get('debugStatus') or raw.get('debug_status') or '').strip()
        if status not in allowed:
            continue
        row = get_case_by_id(request.user, pk)
        if not row:
            continue
        row.debug_status = status
        row.save(update_fields=['debug_status'])
        updated += 1
        if status in (
            InterfaceCaseRunLog.STATUS_PASSED,
            InterfaceCaseRunLog.STATUS_FAILED,
        ):
            run_logs.append(
                InterfaceCaseRunLog(
                    user=request.user,
                    case=row,
                    case_id_snapshot=pk,
                    status=status,
                )
            )
    if run_logs:
        InterfaceCaseRunLog.objects.bulk_create(run_logs)
    return Response({'updated': updated, 'logged': len(run_logs)})

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@renderer_classes([ServerSentEventsRenderer, JSONRenderer])
def case_debug_batch(request):
    """批量调试用例。请求体：case_ids, env?, execution_id?, options?"""
    case_ids = _parse_case_id_list(request.data.get('case_ids'))
    if not case_ids:
        return JsonResponse({'message': '请至少选择一条用例'}, status=400)

    owned = filter_owned_case_ids(request.user, case_ids)
    missing = [pk for pk in case_ids if pk not in owned]
    if missing:
        return JsonResponse({'message': '部分用例不存在', 'missing_ids': missing}, status=400)

    options_in = request.data.get('options') if isinstance(request.data.get('options'), dict) else {}
    payload = {
        'case_ids': case_ids,
        'env': (request.data.get('env') or getattr(settings, 'AUTOTEST_DEBUG_ENV', 'test') or 'test').strip(),
        'options': {
            'stop_on_failure': bool(options_in.get('stop_on_failure', False)),
            'include_skipped': bool(options_in.get('include_skipped', False)),
        },
    }
    logger.info('批量调试 case_ids=%s', case_ids)
    execution_id = (request.data.get('execution_id') or '').strip()
    if execution_id:
        payload['execution_id'] = execution_id

    response = StreamingHttpResponse(
        _safe_engine_sse_stream(payload),
        content_type='text/event-stream; charset=utf-8',
    )
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response
