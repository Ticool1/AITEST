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

def _generate_conversation_title(text: str) -> str:
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return "新对话"
    return cleaned[:18] + ("..." if len(cleaned) > 18 else "")

def _conversation_scope(conversation: InterfaceTestConversation) -> tuple[str, str]:
    project_name = (conversation.project_name or '').strip()
    system_name = (conversation.system_name or '').strip()
    if project_name and system_name:
        return project_name, system_name
    parts = (conversation.title or '').split('-', 1)
    return (
        (parts[0].strip() if parts else ''),
        (parts[1].strip() if len(parts) > 1 else ''),
    )

def _conversation_title(base: str) -> str:
    """对话标题：允许重复，仅做截断。"""
    max_len = 120
    base = (base or "").strip() or "新对话"
    return base[:max_len]

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def conversation_list(request):
    conversations = conversations_queryset(request.user).select_related('user').order_by('-updated_at')
    items = []
    for x in conversations:
        item = {
            'id': x.id,
            'title': x.title,
            'purpose': (getattr(x, 'purpose', '') or 'interface'),
            'project_name': (x.project_name or '').strip(),
            'system_name': (x.system_name or '').strip(),
            'updated_at': x.updated_at,
        }
        if is_platform_admin(request.user):
            item['owner'] = _actor_display(x.user)
        items.append(item)
    return Response({'items': items})

CHAT_MESSAGES_DEFAULT_LIMIT = 10

CHAT_MESSAGES_MAX_LIMIT = 50

def _paginated_conversation_messages(
    conversation: InterfaceTestConversation,
    *,
    limit: int | None = None,
    before_id: int | None = None,
) -> tuple[list[InterfaceTestMessage], bool]:
    """按时间正序返回一页消息；before_id 为当前已加载最早一条的 id。"""
    page_size = CHAT_MESSAGES_DEFAULT_LIMIT if limit is None else min(max(int(limit), 1), CHAT_MESSAGES_MAX_LIMIT)
    qs = conversation.messages.order_by('-id')
    if before_id is not None:
        qs = qs.filter(id__lt=before_id)
    batch = list(qs[:page_size])
    batch.reverse()
    has_more = bool(batch) and conversation.messages.filter(id__lt=batch[0].id).exists()
    return batch, has_more

def _serialize_conversation_messages(messages: list[InterfaceTestMessage]) -> list[dict]:
    return [
        {
            'id': m.id,
            'role': m.role,
            'content': m.content,
            'created_at': m.created_at,
        }
        for m in messages
    ]

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def conversation_detail(request, conversation_id):
    conversation = get_conversation_by_id(request.user, conversation_id)
    if not conversation:
        return Response({'message': '会话不存在'}, status=404)
    project_name, system_name = _conversation_scope(conversation)

    raw_limit = request.query_params.get('limit')
    raw_before = request.query_params.get('before_id')
    limit = None
    before_id = None
    if raw_limit not in (None, ''):
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            return Response({'message': 'limit 无效'}, status=400)
    if raw_before not in (None, ''):
        try:
            before_id = int(raw_before)
        except (TypeError, ValueError):
            return Response({'message': 'before_id 无效'}, status=400)

    batch, has_more = _paginated_conversation_messages(
        conversation,
        limit=limit,
        before_id=before_id,
    )

    return Response({
        'id': conversation.id,
        'title': conversation.title,
        'project_name': project_name,
        'module_name': system_name,
        'system_name': system_name,
        'purpose': (conversation.purpose or 'interface'),
        'case_module_name': (conversation.case_module_name or '').strip(),
        'messages': _serialize_conversation_messages(batch),
        'has_more_messages': has_more,
    })

@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def conversation_delete(request, conversation_id):
    conversation = get_conversation_by_id(request.user, conversation_id)
    if not conversation:
        return Response({'message': '会话不存在'}, status=404)
    conversation.delete()
    return Response({'ok': True})

_CONVERSATION_PURPOSES = {
    'functional': '功能测试',
    'interface': '接口测试',
    'performance': '性能测试',
    'other': '其他',
}

def _conversation_payload(conversation: InterfaceTestConversation) -> dict:
    system_name = (conversation.system_name or '').strip()
    return {
        'conversation_id': conversation.id,
        'title': conversation.title,
        'purpose': conversation.purpose or 'interface',
        'project_name': (conversation.project_name or '').strip(),
        'module_name': system_name,
        'system_name': system_name,
        'case_module_name': conversation.case_module_name or '',
    }


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def conversation_create(request):
    purpose = (request.data.get('purpose') or 'interface').strip()
    if purpose not in _CONVERSATION_PURPOSES:
        return Response({'message': '对话目的无效'}, status=400)
    project_name = (request.data.get('project_name') or '').strip()
    module_name = (request.data.get('module_name') or request.data.get('system_name') or '').strip()
    case_module_name = (request.data.get('case_module_name') or request.data.get('caseModuleName') or '').strip()
    title = (
        _conversation_title(f'{project_name}-{module_name}')
        if project_name and module_name
        else _CONVERSATION_PURPOSES[purpose]
    )
    conversation = InterfaceTestConversation.objects.create(
        user=request.user,
        title=title,
        purpose=purpose,
        project_name=project_name,
        system_name=module_name,
        case_module_name=case_module_name[:128],
    )
    return Response(_conversation_payload(conversation))

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def conversation_send(request):
    """非流式发送（兼容）；新前端请用 conversation_send_stream。"""
    content = (request.data.get('content') or '').strip()
    conversation_id = request.data.get('conversation_id')
    if not content:
        return Response({'message': '消息不能为空'}, status=400)
    try:
        ctx = prepare_conversation_turn(
            request.user,
            content,
            conversation_id=conversation_id,
            locked_case_id=request.data.get('locked_case_id'),
        )
    except ValueError as exc:
        return Response({'message': str(exc)}, status=404)
    ctx.scope_hint = attach_lark_material(
        request.user,
        ctx.content,
        ctx.scope_hint,
        ctx.history_pairs,
    )
    reply = generate_interface_assistant_reply(
        ctx.content,
        ctx.memory_summary,
        ctx.history_pairs,
        scope_hint=ctx.scope_hint,
        saved_cases_hint=ctx.saved_cases_hint,
        model_name=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY or '',
    )
    reply = finalize_assistant_reply(
        ctx,
        reply,
        user=request.user,
        model_name=settings.OPENAI_MODEL,
        api_key=settings.OPENAI_API_KEY or '',
    )
    return Response({
        'conversation_id': ctx.conversation.id,
        'title': ctx.conversation.title,
        'assistant': reply,
    })

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@renderer_classes([ServerSentEventsRenderer, JSONRenderer])
def conversation_send_stream(request):
    """流式发送：token 事件实时推送，探针/enrich 在 done 之后可选执行。"""
    content = (request.data.get('content') or '').strip()
    if not content:
        return Response({'message': '消息不能为空'}, status=400)
    raw_cid = request.data.get('conversation_id')
    conversation_id = None
    if raw_cid is not None and raw_cid != '':
        try:
            conversation_id = int(raw_cid)
        except (TypeError, ValueError):
            return Response({'message': 'conversation_id 无效'}, status=400)
    raw_locked = request.data.get('locked_case_id')
    locked_case_id = None
    if raw_locked is not None and raw_locked != '':
        try:
            locked_case_id = int(raw_locked)
        except (TypeError, ValueError):
            return Response({'message': 'locked_case_id 无效'}, status=400)

    response = StreamingHttpResponse(
        stream_conversation_send(
            request.user,
            content,
            conversation_id=conversation_id,
            locked_case_id=locked_case_id,
        ),
        content_type='text/event-stream; charset=utf-8',
    )
    response['Cache-Control'] = 'no-cache'
    response['X-Accel-Buffering'] = 'no'
    return response

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def capability_list(request):
    """对话里可用 @ 引用的 Agent、技能和插件。"""
    from langraph.interface.capabilities import capability_catalog

    return Response({'items': capability_catalog()})
