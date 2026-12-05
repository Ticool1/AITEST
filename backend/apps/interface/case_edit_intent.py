"""识别用户本轮要编辑的已有用例（标题/ID/上下文/路径等），无需手动锁定。"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .case_identity import filter_rows_by_case_identity
from .case_schema import extract_case_json_block
from .conversation_intent import extract_user_turn_for_intent

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser

    from .models import InterfaceTestCase, InterfaceTestConversation

_CASE_ID_RE = re.compile(
    r'(?:用例\s*(?:ID|id|编号)?|case\s*id|#)\s*[:：]?\s*(\d{1,9})',
    re.I,
)
_STANDALONE_ID_RE = re.compile(r'(?:^|[\s，,。])(?:#|＃)(\d{1,9})(?:[\s，,。]|$)')

_EDIT_SIGNAL_RE = re.compile(
    r'改|修改|调整|更新|优化|换成|改为|改成|重写|修正|编辑|'
    r'按(上文|上面|刚才|前述)|继续.{0,6}改|'
    r'刚才|上面|这条|该用例|刚生成|刚保存|上一轮|前述|'
    r'标题.{0,8}(改|换|优化|调整)|用例.{0,12}(改|修改|调整|优化)',
    re.I,
)

_CREATE_SIGNAL_RE = re.compile(
    r'生成|新增|补充|再写|再来|新建|写一?条新|多写|追加',
    re.I,
)

_CONTEXTUAL_RE = re.compile(
    r'刚才|上面|这条|该用例|刚生成|刚保存|上一轮|按(上文|上面|刚才|前述)|继续',
    re.I,
)

_URL_PATH_RE = re.compile(r'(/[\w./?&=%\-{}]+)')
_TITLE_CHANGE_RE = re.compile(
    r'(?:标题|用例名|用例名称|名字|名称).{0,12}?'
    r'(?:改|换|更新|调整|设为|写成|叫做|叫)(?:成|为|做)'
    r'[\s「『"\'《:：]*([^」』"\'》\n,，。!！?？]+)',
    re.I,
)
_TITLE_CHANGE_QUOTED_RE = re.compile(
    r'(?:标题|用例名|用例名称).{0,8}?'
    r'[「『"\'《]([^」』"\'》\n]+)[」』"\'》]',
    re.I,
)
_TITLE_CHANGE_SHORT_RE = re.compile(
    r'(?:改|换|更新)(?:成|为)\s*[「『"\'《]*([^」』"\'》\n,，。!！?？]+)',
    re.I,
)
_TITLE_CORRECTION_RE = re.compile(
    r'(?:不是|并非|别|勿|不要).{2,48}?(?:是|应为|应该是|写成|叫)'
    r'[\s「『"\'《:：]*([^」』"\'》\n,，。!！?？]+)',
    re.I,
)

_TITLE_FILLER_ONLY = frozenset({
    '一下', '一下哦', '改', '好的', '好吧', '哦', '呀', '呢', '啊', '呗',
    '成', '为', '做', '下', '点', '点点', '点儿', '改一下', '换一下',
})


def _is_plausible_requested_title(title: str) -> bool:
    t = re.sub(r'\s+', '', (title or '').strip()).strip('」』"\'》')
    if len(t) < 2:
        return False
    if t in _TITLE_FILLER_ONLY:
        return False
    if re.fullmatch(r'[一下哦呀呢啊呗成做为做改点]+', t):
        return False
    return True


def _normalize_url(url: str) -> str:
    url = (url or '').strip()
    if url.startswith('http://') or url.startswith('https://'):
        from urllib.parse import urlparse

        parsed = urlparse(url)
        url = parsed.path or '/'
        if parsed.query:
            url = f'{url}?{parsed.query}'
    if url and not url.startswith('/'):
        url = '/' + url.lstrip('/')
    return url


def _scoped_cases_qs(
    user: AbstractBaseUser,
    project_name: str,
    system_name: str,
    *,
    scope_user,
):
    from .interface_permissions import is_platform_admin
    from .models import InterfaceTestCase

    qs = InterfaceTestCase.objects.filter(
        project_name=project_name,
        system_name=system_name,
    )
    owner = scope_user if scope_user is not None else user
    if not is_platform_admin(user):
        qs = qs.filter(user=owner)
    elif scope_user is not None:
        qs = qs.filter(user=scope_user)
    return qs.order_by('-updated_at', '-id')


def _parse_case_ids_from_message(text: str) -> list[int]:
    ids: list[int] = []
    for pat in (_CASE_ID_RE, _STANDALONE_ID_RE):
        for m in pat.finditer(text):
            try:
                pk = int(m.group(1))
            except (TypeError, ValueError):
                continue
            if pk > 0 and pk not in ids:
                ids.append(pk)
    return ids


def _recent_draft_cases(conversation: InterfaceTestConversation) -> list[dict]:
    messages = list(
        conversation.messages.filter(role='assistant').order_by('-id')[:8],
    )
    for msg in messages:
        block = extract_case_json_block(msg.content or '')
        if not block or not isinstance(block.get('cases'), list):
            continue
        drafts = [c for c in block['cases'] if isinstance(c, dict)]
        if drafts:
            return drafts
    return []


def _resolve_draft_to_case_id(
    qs,
    draft: dict,
) -> int | None:
    title = (draft.get('title') or '').strip()
    url = _normalize_url(str(draft.get('url') or ''))
    method = (draft.get('method') or 'POST').strip().upper()
    if not url:
        return None

    norm = {
        'title': title,
        'url': url,
        'method': method,
        'case_request_headers': draft.get('caseRequestHeaders') or draft.get('case_request_headers'),
        'request_params': draft.get('requestParams') or draft.get('request_params'),
        'body_type': draft.get('bodyType') or draft.get('body_type') or 'json',
    }
    base_qs = qs.filter(url=url, method=method)
    if title:
        candidates = list(base_qs.filter(title=title).order_by('-id')[:12])
        matches = filter_rows_by_case_identity(candidates, norm)
        if len(matches) == 1:
            return matches[0].id
    return None


def _title_in_message(title: str, message: str) -> bool:
    title = (title or '').strip()
    if len(title) < 4:
        return False
    compact_title = re.sub(r'\s+', '', title)
    compact_msg = re.sub(r'\s+', '', message)
    return title in message or compact_title in compact_msg


def _best_title_match(cases: list[InterfaceTestCase], message: str) -> InterfaceTestCase | None:
    hits: list[tuple[int, InterfaceTestCase]] = []
    for row in cases:
        title = (row.title or '').strip()
        if not title:
            continue
        if _title_in_message(title, message):
            hits.append((len(title), row))
    if not hits:
        return None
    hits.sort(key=lambda x: x[0], reverse=True)
    return hits[0][1]


def _url_match(cases: list[InterfaceTestCase], message: str) -> InterfaceTestCase | None:
    paths = [_normalize_url(m.group(1)) for m in _URL_PATH_RE.finditer(message)]
    if not paths:
        return None
    hits: list[InterfaceTestCase] = []
    for path in paths:
        for row in cases:
            if _normalize_url(row.url) == path:
                hits.append(row)
    if len(hits) == 1:
        return hits[0]
    return None


def is_broken_case_title(title: str) -> bool:
    t = (title or '').strip()
    if len(t) < 3:
        return True
    return not _is_plausible_requested_title(t)


_ASSISTANT_QUOTED_TITLE_RE = re.compile(
    r'(?:标题|更名|改成|改为|更名为|正名(?:为)?)'
    r'.{0,32}?[「『]([^」』]{2,64})[」』]',
    re.I,
)


def extract_title_from_assistant_prose(reply: str) -> str | None:
    """主模型说明里写了「xxx」但 case-json title 损坏时，从说明回填。"""
    text = (reply or '').strip()
    if not text:
        return None
    m = _ASSISTANT_QUOTED_TITLE_RE.search(text)
    if m:
        title = (m.group(1) or '').strip()
        if not is_broken_case_title(title):
            return title[:256]
    for m in re.finditer(r'[「『]([^」』]{3,64})[」』]', text):
        title = (m.group(1) or '').strip()
        if not is_broken_case_title(title):
            return title[:256]
    return None


def user_requests_title_edit(user_message: str) -> bool:
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if not turn or not _EDIT_SIGNAL_RE.search(turn):
        return False
    if re.search(r'标题|用例名|更名|名字', turn, re.I):
        return True
    return bool(extract_requested_case_title(user_message))


def reconcile_case_title(
    case: dict[str, Any],
    *,
    user_message: str = '',
    reply: str = '',
    forced_title: str | None = None,
) -> None:
    """case-json 标题过短/口语残片时，优先用户指定与助手说明中的书名号标题。"""
    if not is_broken_case_title(str(case.get('title') or '')):
        return
    for cand in (
        forced_title,
        extract_requested_case_title(user_message),
        extract_title_from_assistant_prose(reply),
    ):
        if cand and not is_broken_case_title(cand):
            case['title'] = cand[:256]
            return


def extract_requested_case_title(user_message: str) -> str | None:
    """从「把标题改成 xxx」等表述提取用户指定的新标题（口语填充词不提取，交给 LLM）。"""
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if not turn:
        return None
    for pat in (
        _TITLE_CHANGE_QUOTED_RE,
        _TITLE_CHANGE_RE,
        _TITLE_CORRECTION_RE,
        _TITLE_CHANGE_SHORT_RE,
    ):
        m = pat.search(turn)
        if not m:
            continue
        title = (m.group(1) or '').strip().strip('」』"\'》')
        if _is_plausible_requested_title(title):
            return title[:256]
    return None


def should_skip_auto_case_titles(
    cases: list[dict],
    *,
    user_message: str,
    edit_case_id: int | None,
) -> bool:
    """用户/主模型已指定标题时，勿再用 URL+参数 自动生成标题覆盖。"""
    if extract_requested_case_title(user_message):
        if len(cases) == 1:
            return True
        # 多条用例时仅首条可能沿用用户指定标题，其余仍须补全
        return all(
            (c.get('title') or '').strip() and not is_broken_case_title(str(c.get('title') or ''))
            for c in cases
        )
    if edit_case_id and len(cases) == 1:
        return True
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if (
        len(cases) == 1
        and _EDIT_SIGNAL_RE.search(turn)
        and not _CREATE_SIGNAL_RE.search(turn)
    ):
        existing = (cases[0].get('title') or '').strip()
        if not is_broken_case_title(existing):
            return True
    return False


_NO_PROBE_RERUN_RE = re.compile(
    r'参数|断言|url|路径|方法|cookie|请求头|header|body|响应',
    re.I,
)

_ASSERT_REPLACE_ONLY_RE = re.compile(
    r'(?:只|仅)(?:保留|留)|其他(?:的)?不要|其余不要|别的不要|'
    r'不要其他|去掉其他|删掉其他|删除其他',
    re.I,
)


def user_wants_assert_replace_only(user_message: str) -> bool:
    """用户要求断言只保留指定字段（勿与第二段 LLM 生成结果合并）。"""
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if not turn:
        return False
    return bool(_ASSERT_REPLACE_ONLY_RE.search(turn))


def should_skip_probe_rerun(
    user_message: str,
    *,
    edit_case_id: int | None,
    cases: list[dict],
) -> bool:
    """仅改标题/文案等元数据时，保留上轮探针结果，避免无 cURL 时鉴权失败覆盖 JSON 响应。"""
    if not edit_case_id or len(cases) != 1:
        return False
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if not turn or not _EDIT_SIGNAL_RE.search(turn):
        return False
    if _NO_PROBE_RERUN_RE.search(turn):
        return False
    return bool(extract_requested_case_title(user_message) or _CONTEXTUAL_RE.search(turn))


def inherit_probe_fields_from_history(
    conversation: InterfaceTestConversation,
    case: dict[str, Any],
) -> dict[str, Any]:
    """从对话内最近一条同接口用例草稿继承探针摘要与断言。"""
    url = _normalize_url(str(case.get('url') or ''))
    method = (case.get('method') or 'POST').strip().upper()
    if not url:
        return dict(case)

    out = dict(case)
    for draft in _recent_draft_cases(conversation):
        if _normalize_url(str(draft.get('url') or '')) != url:
            continue
        if (draft.get('method') or 'POST').strip().upper() != method:
            continue
        for key in (
            'responseSummary',
            'response_summary',
            'responseAssert',
            'response_assert',
            'probeError',
            'probe_error',
            'extractData',
            'extract_data',
            'preCase',
            'pre_case',
        ):
            if key in draft and draft[key] not in (None, '', {}):
                out[key] = draft[key]
        break
    return out


def detect_case_edit_target(
    user_message: str,
    *,
    user: AbstractBaseUser,
    conversation: InterfaceTestConversation,
    project_name: str,
    system_name: str,
    manual_case_id: int | None = None,
) -> int | None:
    """
    推断用户本轮要更新的用例 ID。
    支持：显式 ID、完整/部分标题、上下文指代、路径匹配、对话内最近生成的用例。
    """
    if not (project_name and system_name):
        return None

    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    if not turn:
        return None

    scope_user = conversation.user
    qs = _scoped_cases_qs(user, project_name, system_name, scope_user=scope_user)
    scoped_cases = list(qs[:200])

    if manual_case_id and qs.filter(id=manual_case_id).exists():
        return manual_case_id

    for pk in _parse_case_ids_from_message(turn):
        if qs.filter(id=pk).exists():
            return pk

    title_hit = _best_title_match(scoped_cases, turn)
    if title_hit:
        has_edit = bool(_EDIT_SIGNAL_RE.search(turn))
        is_short = len(re.sub(r'\s+', '', turn)) <= max(len(title_hit.title) * 2, 48)
        if has_edit or is_short or not _CREATE_SIGNAL_RE.search(turn):
            return title_hit.id

    has_edit_signal = bool(_EDIT_SIGNAL_RE.search(turn))
    has_create_signal = bool(_CREATE_SIGNAL_RE.search(turn))
    if has_create_signal and not has_edit_signal:
        return None

    if has_edit_signal or bool(_CONTEXTUAL_RE.search(turn)):
        url_hit = _url_match(scoped_cases, turn)
        if url_hit:
            return url_hit.id

        drafts = _recent_draft_cases(conversation)
        if drafts:
            resolved = _resolve_draft_to_case_id(qs, drafts[0])
            if resolved:
                return resolved

    if has_edit_signal and title_hit:
        return title_hit.id

    return None
