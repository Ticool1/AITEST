"""接口对话发送：SSE 真流式。"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Generator

from django.conf import settings

from backend.apps.accounts.lark_messages import attach_lark_material, wants_lark_material
from langraph.interface.agents import stream_interface_assistant_reply

from .assistant_reply_display import scrub_assistant_reply_text
from .case_schema import CASE_JSON_BLOCK_RE, extract_case_json_block
from .conversation_turn import finalize_assistant_reply, prepare_conversation_turn
from .interface_permissions import is_platform_admin
from .models import InterfaceTestMessage
from .memory_summary import refresh_memory_summary

logger = logging.getLogger(__name__)

_SSE_KEEPALIVE_INTERVAL_SEC = 12


def _sse_keepalive() -> bytes:
    """避免 LLM/探针长时间无事件时代理断开 SSE。"""
    return b': keepalive\n\n'


def _sse_event(event: str, data: dict) -> bytes:
    return f'event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n'.encode('utf-8')


def _persist_assistant(ctx, text: str) -> str:
    final = (text or '').strip()
    InterfaceTestMessage.objects.create(
        conversation=ctx.conversation,
        role='assistant',
        content=final,
    )
    refresh_memory_summary(ctx.conversation)
    ctx.conversation.refresh_from_db()
    return final


def stream_conversation_send(
    user,
    content: str,
    *,
    conversation_id: int | None = None,
    locked_case_id: int | None = None,
) -> Generator[bytes, None, None]:
    try:
        ctx = prepare_conversation_turn(
            user,
            content,
            conversation_id=conversation_id,
            locked_case_id=locked_case_id,
        )
    except ValueError as exc:
        yield _sse_event('error', {'message': str(exc)})
        return
    except Exception:
        logger.exception('准备对话失败')
        yield _sse_event('error', {'message': '准备对话失败'})
        return

    expect_cases = ctx.expect_case_json
    meta_payload = {
        'conversation_id': ctx.conversation.id,
        'title': ctx.conversation.title,
        'skip_case_enrichment': ctx.skip_case_enrichment,
        'expect_case_json': expect_cases,
        'edit_case_id': ctx.edit_case_id,
    }
    if is_platform_admin(user):
        from .views import _actor_display

        meta_payload['owner'] = _actor_display(ctx.conversation.user)
    yield _sse_event('meta', meta_payload)
    if wants_lark_material(ctx.content, ctx.history_pairs):
        yield _sse_event('status', {'phase': 'reading', 'label': '正在读取飞书待办和 @我 的消息…'})
        ctx.scope_hint = attach_lark_material(user, ctx.content, ctx.scope_hint, ctx.history_pairs)

    model_name = settings.OPENAI_MODEL_FAST
    api_key = settings.OPENAI_API_KEY or ''
    parts: list[str] = []

    hide_tokens = expect_cases
    emitted_generating_status = False

    if hide_tokens:
        yield _sse_event('status', {'phase': 'analyzing', 'label': '正在分析并生成用例…'})

    try:
        last_keepalive = time.monotonic()
        for delta in stream_interface_assistant_reply(
            ctx.content,
            ctx.memory_summary,
            ctx.history_pairs,
            scope_hint=ctx.scope_hint,
            saved_cases_hint=ctx.saved_cases_hint,
            model_name=model_name,
            api_key=api_key,
        ):
            parts.append(delta)
            now = time.monotonic()
            if hide_tokens and now - last_keepalive >= _SSE_KEEPALIVE_INTERVAL_SEC:
                last_keepalive = now
                yield _sse_keepalive()
            if not hide_tokens:
                yield _sse_event('token', {'delta': delta})
            else:
                joined = ''.join(parts)
                if not emitted_generating_status and (
                    CASE_JSON_BLOCK_RE.search(joined) or '{"cases"' in joined
                ):
                    emitted_generating_status = True
                    yield _sse_event('status', {'phase': 'generating', 'label': '正在整理用例结构…'})
    except Exception:
        logger.exception('流式生成失败')
        yield _sse_event('error', {'message': 'AI 暂时无法响应，请稍后重试'})
        return

    reply = scrub_assistant_reply_text(''.join(parts).strip())
    has_cases = bool(extract_case_json_block(reply))
    needs_enrich = not ctx.skip_case_enrichment and has_cases
    if has_cases:
        yield _sse_event('status', {'phase': 'structuring', 'label': '用例已生成，正在加载…'})
    yield _sse_event(
        'done',
        {
            'assistant': reply,
            'skip_case_enrichment': ctx.skip_case_enrichment,
            'needs_enrichment': needs_enrich,
        },
    )

    try:
        if needs_enrich:
            yield _sse_event('status', {'phase': 'enriching', 'label': '正在验证接口并完善断言…'})
            yield _sse_event('enriching', {})
            yield _sse_keepalive()
            final = finalize_assistant_reply(
                ctx,
                reply,
                user=user,
                model_name=model_name,
                api_key=api_key,
            )
            yield _sse_event('final', {'assistant': final})
        else:
            final = finalize_assistant_reply(
                ctx,
                reply,
                user=user,
                model_name=model_name,
                api_key=api_key,
            )
            yield _sse_event('final', {'assistant': final})
    except Exception:
        logger.exception('保存或 enrich 失败')
        try:
            final = _persist_assistant(ctx, reply)
            yield _sse_event('final', {'assistant': final, 'enrich_failed': True})
        except Exception:
            yield _sse_event('error', {'message': '保存回复失败'})
            return

    yield _sse_event('end', {'conversation_id': ctx.conversation.id})
