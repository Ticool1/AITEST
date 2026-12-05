"""接口对话单轮：会话准备、scope 与模型上下文。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.conf import settings

from .case_edit_intent import detect_case_edit_target
from .case_probe import find_active_project, should_run_case_probe
from .conversation_intent import (
    expects_interface_case_json,
    is_qa_without_case_intent,
    should_skip_case_enrichment,
    user_requests_case_chaining,
)
from langraph.interface.capabilities import (
    blocks_interface_case_json,
    build_citation_hint,
    parse_mentions,
)
from langraph.interface.prompts.interface_assert_prompt import INTERFACE_CHAT_PROBE_DRAFT_HINT
from langraph.interface.prompts.interface_chat_prompt import (
    INTERFACE_CHAT_BATCH_INDEPENDENT_HINT,
    INTERFACE_CHAT_QA_TURN_HINT,
)
from .memory_summary import (
    build_case_edit_hint,
    build_llm_history_pairs,
    build_saved_cases_hint,
    refresh_memory_summary,
)
from .models import InterfaceTestConversation, InterfaceTestMessage

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser


@dataclass
class ConversationTurnContext:
    conversation: InterfaceTestConversation
    content: str
    history_pairs: list[tuple[str, str]]
    memory_summary: str
    scope_hint: str
    saved_cases_hint: str
    edit_case_id: int | None
    project_name: str
    system_name: str
    project: object | None
    skip_case_enrichment: bool
    expect_case_json: bool


_PURPOSE_HINTS = {
    'functional': (
        '【内部-勿写入用户可见说明】这条会话关联功能测试，只作背景。'
        '用户问什么就答什么；要功能用例就写完整的前置、步骤和预期，不要拒绝。'
    ),
    'performance': (
        '【内部-勿写入用户可见说明】这条会话关联性能测试，只作背景。'
        '用户问什么就答什么；要性能方案就写出场景、指标和思路，不要拒绝。'
    ),
    'other': (
        '【内部-勿写入用户可见说明】这条会话没有限定测试类型。'
        '按用户话题完整回答，不要默认生成接口用例。'
    ),
    'interface': (
        '【内部-勿写入用户可见说明】这条会话关联了接口测试项目，只作背景。'
        '只有用户要求生成或修改接口用例，或引用了 @接口用例 时才输出 case-json。'
        '其他问题按通用助手直接回答。'
    ),
}


def _purpose_hint(purpose: str) -> str:
    return _PURPOSE_HINTS.get(purpose, _PURPOSE_HINTS['interface'])


def _conversation_scope(conversation: InterfaceTestConversation) -> tuple[str, str]:
    return (
        (conversation.project_name or '').strip(),
        (conversation.system_name or '').strip(),
    )


def _generate_conversation_title(text: str) -> str:
    cleaned = ' '.join((text or '').strip().split())
    if not cleaned:
        return '新对话'
    return cleaned[:18] + ('...' if len(cleaned) > 18 else '')


def _conversation_title(base: str) -> str:
    max_len = 120
    base = (base or '').strip() or '新对话'
    return base[:max_len]


def _parse_locked_case_id(raw) -> int | None:
    if raw is None or raw == '':
        return None
    try:
        pk = int(raw)
    except (TypeError, ValueError):
        return None
    return pk if pk > 0 else None


def prepare_conversation_turn(
    user: AbstractBaseUser,
    content: str,
    *,
    conversation_id: int | None = None,
    title_from_content=None,
    locked_case_id: int | None = None,
) -> ConversationTurnContext:
    content = (content or '').strip()
    if conversation_id:
        from .interface_permissions import get_conversation_by_id

        conversation = get_conversation_by_id(user, conversation_id)
        if not conversation:
            raise ValueError('会话不存在')
    else:
        title_fn = title_from_content or _generate_conversation_title
        conversation = InterfaceTestConversation.objects.create(
            user=user,
            title=_conversation_title(title_fn(content)),
        )

    InterfaceTestMessage.objects.create(
        conversation=conversation,
        role='user',
        content=content,
    )
    refresh_memory_summary(conversation)
    conversation.refresh_from_db(fields=['memory_summary'])

    history_pairs = build_llm_history_pairs(conversation, exclude_last_user=True)
    project_name, system_name = _conversation_scope(conversation)
    skip_enrich = should_skip_case_enrichment(content)
    expect_cases = expects_interface_case_json(content, skip_case_enrichment=skip_enrich)

    scope_hint = _purpose_hint(getattr(conversation, 'purpose', '') or 'interface')
    cited = parse_mentions(content)
    if any(item.id == 'interface-case' for item in cited) and not skip_enrich:
        expect_cases = True
    elif blocks_interface_case_json(content):
        skip_enrich = True
        expect_cases = False
    if project_name:
        scope_hint = (
            f'{scope_hint}\n'
            f'【内部-勿写入用户可见说明】项目={project_name}，系统={system_name}；'
            '域名/鉴权由平台注入，勿写入 case-json 与回复说明。'
        ).strip()
    project = (
        find_active_project(user, project_name, system_name)
        if project_name and system_name
        else None
    )
    if (
        not skip_enrich
        and should_run_case_probe(project_name, system_name, project)
    ):
        scope_hint = f'{scope_hint}\n{INTERFACE_CHAT_PROBE_DRAFT_HINT}'.strip()
    answer_in_prose = is_qa_without_case_intent(content) or (
        blocks_interface_case_json(content)
        and not any(item.id == 'interface-case' for item in cited)
    )
    if answer_in_prose:
        scope_hint = f'{scope_hint}\n{INTERFACE_CHAT_QA_TURN_HINT}'.strip()
    elif expect_cases and not user_requests_case_chaining(content):
        scope_hint = f'{scope_hint}\n{INTERFACE_CHAT_BATCH_INDEPENDENT_HINT}'.strip()
    citation_hint = build_citation_hint(cited)
    if citation_hint:
        scope_hint = f'{scope_hint}\n{citation_hint}'.strip()

    hint_owner = conversation.user if conversation else user
    saved_cases_hint = build_saved_cases_hint(
        user,
        project_name,
        system_name,
        scope_user=hint_owner,
    )
    locked_id = _parse_locked_case_id(locked_case_id)
    edit_id = detect_case_edit_target(
        content,
        user=user,
        conversation=conversation,
        project_name=project_name,
        system_name=system_name,
        manual_case_id=locked_id,
    )
    edit_hint = ''
    if edit_id:
        edit_hint = build_case_edit_hint(
            user,
            edit_id,
            project_name,
            system_name,
        )
    if edit_hint:
        saved_cases_hint = f'{edit_hint}\n\n{saved_cases_hint}'.strip() if saved_cases_hint else edit_hint

    return ConversationTurnContext(
        conversation=conversation,
        content=content,
        history_pairs=history_pairs,
        memory_summary=conversation.memory_summary or '',
        scope_hint=scope_hint,
        saved_cases_hint=saved_cases_hint,
        edit_case_id=edit_id,
        project_name=project_name,
        system_name=system_name,
        project=project,
        skip_case_enrichment=skip_enrich,
        expect_case_json=expect_cases,
    )


def finalize_assistant_reply(
    ctx: ConversationTurnContext,
    reply: str,
    *,
    user,
    model_name: str | None = None,
    api_key: str | None = None,
) -> str:
    from .assistant_reply_display import scrub_assistant_reply_text
    from .case_edit_intent import extract_requested_case_title, should_skip_auto_case_titles
    from .case_probe_enrich import enrich_reply_with_probe
    from .case_schema import extract_case_json_block, strip_case_json_from_reply
    from .case_title import normalize_reply_case_titles

    model_name = model_name or settings.OPENAI_MODEL_FAST
    api_key = api_key if api_key is not None else (settings.OPENAI_API_KEY or '')

    final = (reply or '').strip()
    block = extract_case_json_block(final)
    if ctx.skip_case_enrichment and block:
        final = strip_case_json_from_reply(final)
        block = None
    if not ctx.skip_case_enrichment and block:
        final = enrich_reply_with_probe(
            final,
            user=user,
            project_name=ctx.project_name,
            system_name=ctx.system_name,
            model_name=model_name,
            api_key=api_key,
            user_message=ctx.content,
            edit_case_id=ctx.edit_case_id,
            conversation=ctx.conversation,
        )
    elif block:
        cases = block.get('cases') if isinstance(block.get('cases'), list) else []
        final = normalize_reply_case_titles(
            final,
            model_name=model_name,
            api_key=api_key,
            skip_auto_titles=should_skip_auto_case_titles(
                [c for c in cases if isinstance(c, dict)],
                user_message=ctx.content,
                edit_case_id=ctx.edit_case_id,
            ),
            forced_title=extract_requested_case_title(ctx.content),
            user_message=ctx.content,
        )

    final = scrub_assistant_reply_text(final)
    InterfaceTestMessage.objects.create(
        conversation=ctx.conversation,
        role='assistant',
        content=final,
    )
    refresh_memory_summary(ctx.conversation)
    ctx.conversation.refresh_from_db()
    return final
