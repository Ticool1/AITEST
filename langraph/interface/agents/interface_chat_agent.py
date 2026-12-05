from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Sequence

from langraph.interface.openai_client import get_openai_client
from langraph.interface.prompts.interface_chat_prompt import INTERFACE_CHAT_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

_FALLBACK_HINT = (
    '可以继续提问，或用 @功能用例、@接口用例、@性能方案、@飞书 引用对应能力。'
)

_USER_LLM_UNAVAILABLE = (
    '抱歉，AI 暂时无法响应，请稍后重试。\n' + _FALLBACK_HINT
)


def _fallback_reply(*, reason: str) -> str:
    logger.warning('interface_chat fallback: %s', reason)
    return _USER_LLM_UNAVAILABLE


def build_interface_chat_user_content(
    current_message: str,
    memory_summary: str,
    history_messages: Sequence[tuple[str, str]],
    *,
    scope_hint: str = '',
    saved_cases_hint: str = '',
) -> str:
    current_message = (current_message or '').strip()
    blocks: list[str] = []
    if saved_cases_hint.strip():
        blocks.append(saved_cases_hint.strip())
    if memory_summary.strip():
        blocks.append(
            f'【历史摘要（较早对话折叠，完整记录仍在平台）】\n{memory_summary.strip()}'
        )
    if history_messages:
        history_lines: list[str] = []
        for role, content in history_messages:
            label = '用户' if role == 'user' else '小亿'
            history_lines.append(f'{label}: {content}')
        blocks.append(
            '【近期对话（仅供理解上下文，勿默认重复执行其中的任务）】\n'
            + '\n'.join(history_lines)
        )
    turn_text = current_message
    hint = (scope_hint or '').strip()
    if hint:
        turn_text = f'{turn_text}\n{hint}'
    blocks.append(f'【本轮用户输入（你必须优先且主要回应以下内容）】\n{turn_text}')
    return '\n\n'.join(blocks)


def generate_interface_assistant_reply(
    current_message: str,
    memory_summary: str,
    history_messages: Sequence[tuple[str, str]],
    *,
    scope_hint: str = '',
    saved_cases_hint: str = '',
    model_name: str,
    api_key: str,
) -> str:
    current_message = (current_message or '').strip()
    if not current_message:
        return '请先输入你的问题。'
    user_content = build_interface_chat_user_content(
        current_message,
        memory_summary,
        history_messages,
        scope_hint=scope_hint,
        saved_cases_hint=saved_cases_hint,
    )
    if api_key:
        try:
            client = get_openai_client(api_key=api_key)
            completion = client.chat.completions.create(
                model=model_name,
                messages=[
                    {'role': 'system', 'content': INTERFACE_CHAT_SYSTEM_PROMPT},
                    {'role': 'user', 'content': user_content},
                ],
                temperature=0.4,
                max_tokens=4096,
            )
            content = completion.choices[0].message.content or ''
            if content.strip():
                return content.strip()
            logger.warning('interface_chat empty completion model=%s', model_name)
        except Exception:
            logger.exception('interface_chat non-stream failed model=%s', model_name)
    else:
        logger.warning('interface_chat skipped: OPENAI_API_KEY not set')
    return _fallback_reply(reason='non-stream call failed or empty')


def stream_interface_assistant_reply(
    current_message: str,
    memory_summary: str,
    history_messages: Sequence[tuple[str, str]],
    *,
    scope_hint: str = '',
    saved_cases_hint: str = '',
    model_name: str,
    api_key: str,
) -> Iterator[str]:
    """逐段产出模型增量文本。"""
    current_message = (current_message or '').strip()
    if not current_message:
        yield '请先输入你的问题。'
        return

    user_content = build_interface_chat_user_content(
        current_message,
        memory_summary,
        history_messages,
        scope_hint=scope_hint,
        saved_cases_hint=saved_cases_hint,
    )

    if not api_key:
        logger.warning('interface_chat stream skipped: OPENAI_API_KEY not set')
        yield _fallback_reply(reason='OPENAI_API_KEY not set')
        return

    try:
        client = get_openai_client(api_key=api_key)
        stream = client.chat.completions.create(
            model=model_name,
            messages=[
                {'role': 'system', 'content': INTERFACE_CHAT_SYSTEM_PROMPT},
                {'role': 'user', 'content': user_content},
            ],
            temperature=0.4,
            max_tokens=4096,
            stream=True,
        )
        got_delta = False
        for chunk in stream:
            delta = chunk.choices[0].delta.content or ''
            if delta:
                got_delta = True
                yield delta
        if not got_delta:
            logger.warning('interface_chat stream empty model=%s', model_name)
            yield _fallback_reply(reason='stream returned no content')
    except Exception as exc:
        logger.exception('interface_chat stream failed model=%s', model_name)
        err_text = str(exc)
        if '1000000' in err_text or 'input length' in err_text.lower():
            yield (
                '当前对话上下文过长（可能包含大型接口响应），已超过模型输入上限。\n'
                '请**新建对话**后再发送修改说明（如改标题），或只粘贴简短需求；'
                '历史消息仍完整保留在平台中。\n' + _FALLBACK_HINT
            )
            return
        yield _fallback_reply(reason='stream call failed')
