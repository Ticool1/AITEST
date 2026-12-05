"""接口对话记忆：归档摘要（不删消息）+ 近期全文 + 用例库上下文。"""
from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from .case_schema import CASE_JSON_BLOCK_RE, extract_case_json_block

if TYPE_CHECKING:
    from .models import InterfaceTestCase, InterfaceTestConversation, InterfaceTestMessage

# 超过该条数时，将更早消息折叠进 memory_summary（库内消息全部保留）
MEMORY_SUMMARY_TRIGGER = 20
# 发给模型的近期完整消息条数（不含本轮用户输入）
LLM_RECENT_FULL_COUNT = 10
# 折叠进摘要时，单条非结构化文本上限
SUMMARY_LINE_MAX = 280
# memory_summary 总长度上限
SUMMARY_TOTAL_MAX = 4500
# 发给模型的单条消息上限（探针大响应写入历史后需压缩）
LLM_PER_MESSAGE_MAX = 12_000
# 近期历史总字符预算（qwen 兼容模式上限约 100 万字符）
LLM_HISTORY_TOTAL_MAX = 800_000

_CURL_METHOD_RE = re.compile(r"curl\s+(?:'[^']*'\s+)*-X\s+(\w+)", re.I)
_CURL_URL_RE = re.compile(r"curl\s+(?:'[^']*'\s+)*(?:-X\s+\w+\s+)?['\"]?(https?://[^\s'\"]+|/[^\s'\"]+)", re.I)


def _cap_text(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _summarize_user_content(content: str) -> str:
    raw = " ".join((content or "").split())
    if not raw:
        return "（空）"
    lower = raw.lower()
    if "curl" in lower:
        method = ""
        m = _CURL_METHOD_RE.search(raw)
        if m:
            method = m.group(1).upper()
        url = ""
        u = _CURL_URL_RE.search(raw)
        if u:
            url = u.group(1)
            if url.startswith("http"):
                from urllib.parse import urlparse

                parsed = urlparse(url)
                url = parsed.path or url
                if parsed.query:
                    url = f"{url}?{parsed.query}"
        parts = ["cURL"]
        if method:
            parts.append(method)
        if url:
            parts.append(url)
        head = " ".join(parts)
        return _cap_text(f"{head}；{raw}", SUMMARY_LINE_MAX)
    return _cap_text(raw, SUMMARY_LINE_MAX)


def _summarize_assistant_content(content: str) -> str:
    block = extract_case_json_block(content or "")
    if block and isinstance(block.get("cases"), list):
        items: list[str] = []
        for c in block["cases"][:8]:
            if not isinstance(c, dict):
                continue
            title = (c.get("title") or "").strip()
            method = (c.get("method") or "").strip().upper()
            url = (c.get("url") or "").strip()
            seg = " ".join(x for x in [title, method, url] if x)
            if seg:
                items.append(seg)
        if items:
            return "生成用例：" + "；".join(items)
    compact = " ".join((content or "").split())
    return _cap_text(compact, SUMMARY_LINE_MAX)


def format_message_for_summary(msg: InterfaceTestMessage) -> str:
    prefix = "用户" if msg.role == "user" else "助手"
    if msg.role == "user":
        body = _summarize_user_content(msg.content)
    else:
        body = _summarize_assistant_content(msg.content)
    return f"{prefix}: {body}"


def rebuild_memory_summary(conversation: InterfaceTestConversation) -> str:
    """根据「除最近 N 条外」的全部消息重建摘要；不删除任何消息。"""
    messages = list(conversation.messages.order_by("id"))
    if len(messages) <= MEMORY_SUMMARY_TRIGGER:
        return ""

    archived = messages[: -LLM_RECENT_FULL_COUNT]
    if not archived:
        return ""

    lines = [format_message_for_summary(m) for m in archived]
    summary = "\n".join(lines).strip()
    if len(summary) > SUMMARY_TOTAL_MAX:
        summary = summary[-SUMMARY_TOTAL_MAX :]
        cut = summary.find("\n")
        if cut > 0:
            summary = "…（较早内容已截断）\n" + summary[cut + 1 :]
        else:
            summary = "…" + summary
    return summary


def refresh_memory_summary(conversation: InterfaceTestConversation) -> None:
    summary = rebuild_memory_summary(conversation)
    if conversation.memory_summary != summary:
        conversation.memory_summary = summary
        conversation.save(update_fields=["memory_summary", "updated_at"])


def _compact_response_summary_for_llm(value: Any) -> Any:
    """探针 responseSummary 可能含完整响应体，发给模型前压成统计字段。"""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if len(text) <= 400:
            return text
        try:
            return _compact_response_summary_for_llm(json.loads(text))
        except json.JSONDecodeError:
            return _cap_text(text, 400)
    if not isinstance(value, dict):
        return _cap_text(str(value), 400)

    out: dict[str, Any] = {}
    for key, item in value.items():
        if key in {"body", "body_preview", "response_preview", "_raw_text"}:
            continue
        if key == "data" and isinstance(item, list):
            out["data_len"] = len(item)
            if item and isinstance(item[0], dict):
                out["data_item_keys"] = list(item[0].keys())[:10]
            continue
        if isinstance(item, str) and len(item) > 240:
            out[key] = _cap_text(item, 240)
        elif isinstance(item, list) and len(item) > 5:
            out[f"{key}_len"] = len(item)
        elif isinstance(item, dict) and len(json.dumps(item, ensure_ascii=False)) > 600:
            out[f"{key}_keys"] = list(item.keys())[:15]
        else:
            out[key] = item
    if not out and value.get("status") is not None:
        out["status"] = value["status"]
    return out or {"_note": "响应体已省略"}


def _compact_assistant_content_for_llm(content: str) -> str:
    raw = (content or "").strip()
    if not raw:
        return raw
    block = extract_case_json_block(raw)
    if not block or not isinstance(block.get("cases"), list):
        return _cap_text(raw, LLM_PER_MESSAGE_MAX)

    cases: list[dict[str, Any]] = []
    for row in block["cases"]:
        if not isinstance(row, dict):
            continue
        slim = dict(row)
        for key in ("responseSummary", "response_summary"):
            if key in slim:
                slim[key] = _compact_response_summary_for_llm(slim[key])
        for key in ("requestParams", "request_params"):
            if key not in slim:
                continue
            val = slim[key]
            text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
            if len(text) > 1200:
                slim[key] = _cap_text(text, 1200)
        cases.append(slim)

    compact_json = json.dumps({"cases": cases}, ensure_ascii=False)
    match = CASE_JSON_BLOCK_RE.search(raw)
    if match:
        intro = _cap_text(raw[: match.start()].strip(), 500)
        tail = f"```case-json\n{compact_json}\n```"
        rebuilt = f"{intro}\n\n{tail}".strip() if intro else tail
    else:
        rebuilt = compact_json
    return _cap_text(rebuilt, LLM_PER_MESSAGE_MAX)


def compact_message_for_llm(role: str, content: str) -> str:
    """发给模型的消息体：保留用例结构，去掉探针大响应等冗余。"""
    text = (content or "").strip()
    if not text:
        return text
    if role == "assistant":
        return _compact_assistant_content_for_llm(text)
    if role == "user":
        if len(text) <= LLM_PER_MESSAGE_MAX:
            return text
        if "curl" in text.lower():
            return _summarize_user_content(text)
        return _cap_text(text, LLM_PER_MESSAGE_MAX)
    return _cap_text(text, LLM_PER_MESSAGE_MAX)


def build_llm_history_pairs(
    conversation: InterfaceTestConversation,
    *,
    exclude_last_user: bool = True,
) -> list[tuple[str, str]]:
    """取最近若干条消息供模型阅读（压缩探针大响应，避免超过模型输入上限）。"""
    messages = list(conversation.messages.order_by("id"))
    if exclude_last_user and messages and messages[-1].role == "user":
        messages = messages[:-1]
    recent = messages[-LLM_RECENT_FULL_COUNT:]
    pairs = [(m.role, compact_message_for_llm(m.role, m.content)) for m in recent]
    total = sum(len(body) for _, body in pairs)
    while total > LLM_HISTORY_TOTAL_MAX and len(pairs) > 2:
        _, removed = pairs.pop(0)
        total -= len(removed)
    return pairs


def build_case_edit_hint(
    actor,
    case_id: int,
    project_name: str,
    system_name: str,
) -> str:
    from .interface_permissions import get_case_by_id

    row = get_case_by_id(actor, case_id)
    if not row:
        return ""
    if project_name and (row.project_name or "").strip() != project_name.strip():
        return ""
    if system_name and (row.system_name or "").strip() != system_name.strip():
        return ""

    def _cap_json(text: str, limit: int = 1200) -> str:
        text = (text or "").strip() or "{}"
        if len(text) <= limit:
            return text
        return text[: limit - 1] + "…"

    return (
        "【内部-勿写入用户可见说明】平台已识别用户本轮正在编辑已有用例（勿向用户提及识别过程）。\n"
        f"- 目标用例ID: {row.id}\n"
        f"- 标题: {row.title}\n"
        f"- 方法/路径: {row.method} {row.url}\n"
        f"- requestParams: {_cap_json(row.request_params)}\n"
        f"- responseAssert: {_cap_json(row.response_assert)}\n"
        f"- extractData: {(row.extract_data or '').strip() or '（空）'}\n"
        f"- preCase: {(row.pre_case or '').strip() or '（空）'}\n"
        "本轮若输出 case-json：cases 数组必须且仅含 1 条，是对上述用例的完整更新"
        "（可修改 title/url/method/requestParams/responseAssert/extractData/preCase 等），"
        "禁止新增其它用例，禁止在说明中提及用例ID。"
    )


def build_locked_case_edit_hint(
    actor,
    case_id: int,
    project_name: str,
    system_name: str,
) -> str:
    """兼容旧名。"""
    return build_case_edit_hint(actor, case_id, project_name, system_name)


def build_saved_cases_hint(
    user,
    project_name: str,
    system_name: str,
    *,
    scope_user=None,
    limit: int = 15,
) -> str:
    from .interface_permissions import is_platform_admin
    from .models import InterfaceTestCase

    if not (project_name and system_name):
        return ""

    qs = InterfaceTestCase.objects.filter(
        project_name=project_name,
        system_name=system_name,
    )
    owner = scope_user if scope_user is not None else user
    if not is_platform_admin(user):
        qs = qs.filter(user=owner)
    elif scope_user is not None:
        qs = qs.filter(user=scope_user)
    qs = qs.order_by("-updated_at", "-id")
    rows = list(qs[:limit])
    if not rows:
        return ""

    lines = [
        f"- 用例ID {c.id} | {c.title} | {c.method} {c.url}"
        for c in rows
    ]
    return (
        "【内部-勿写入用户可见说明】本对话/项目已保存用例（识别重复；"
        "preCase 只能引用下列已保存的数字 ID；"
        "本轮对话卡片中尚未保存的用例不可作为 preCase；"
        "用户未明确要求串联时勿配置 extractData/preCase）】\n"
        + "\n".join(lines)
    )
