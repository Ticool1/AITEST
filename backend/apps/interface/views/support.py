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

logger = logging.getLogger(__name__)

def _openai_api_base() -> str | None:
    b = (getattr(settings, 'OPENAI_API_BASE', '') or '').strip()
    return b or None

def _actor_display(user):
    """列表展示用：优先用展示名，其次用户名。"""
    if not user:
        return ''
    name = (getattr(user, 'first_name', None) or '').strip()
    if name:
        return name[:150]
    return (getattr(user, 'username', None) or '')[:150]
