"""把当前用户的飞书待办、@我和群消息摘成给模型看的短文。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

_LARK_TOPIC_RE = re.compile(r'飞书|lark[-\s]?cli|聊天记录|待办|待处理', re.I)
_LARK_READ_RE = re.compile(
    r'聊天|记录|总结|获取|看看|查看|拉取|最近|消息|分析|哪些|处理|有关|相关|任务|待办|该做',
    re.I,
)
_LARK_FOLLOWUP_RE = re.compile(r'有关|相关|待处理|待办|我的|看不到|哪些|权限|处理|该做', re.I)
_IMAGE_RE = re.compile(r'!\[[^\]]*\]\([^)]*\)')
_SPACE_RE = re.compile(r'\s+')
_SCOPE_RE = re.compile(r'scope|permission|forbidden|权限|未授权|9999166|9999167', re.I)

_MAX_CHATS = 3
_MAX_MESSAGES = 4
_MAX_TASKS = 15
_MAX_MENTIONS = 12
_MAX_TEXT = 360
_MAX_DIGEST = 10000
_LOOKBACK_DAYS = 2


def wants_recent_lark_messages(text: str) -> bool:
    raw = text or ''
    if not _LARK_TOPIC_RE.search(raw):
        return False
    return bool(_LARK_READ_RE.search(raw) or '@飞书' in raw)


def wants_lark_material(text: str, history=()) -> bool:
    """本轮要读飞书，或上一轮已经在问飞书、这一轮在追问哪些跟自己有关。"""
    if wants_recent_lark_messages(text):
        return True
    if not _LARK_FOLLOWUP_RE.search(text or ''):
        return False
    for role, previous in history or ():
        if role == 'user' and _LARK_TOPIC_RE.search(previous or ''):
            return True
    return False


def plain_message(content: str) -> str:
    text = _IMAGE_RE.sub('[图片]', content or '')
    text = _SPACE_RE.sub(' ', text).strip()
    if len(text) > _MAX_TEXT:
        return text[:_MAX_TEXT] + '…'
    return text


def render_chat_digest(chats: list[dict], *, empty_note: str, lead: str = '') -> str:
    """chats: [{name, lines: [str]}]。没有消息时用 empty_note。"""
    blocks: list[str] = []
    for chat in chats:
        lines = [line for line in chat.get('lines') or [] if line]
        if not lines:
            continue
        name = (chat.get('name') or '未命名会话').strip() or '未命名会话'
        blocks.append(f'【{name}】\n' + '\n'.join(lines))
    body = '\n\n'.join(blocks).strip() or empty_note
    if len(body) > _MAX_DIGEST:
        body = body[:_MAX_DIGEST] + '\n…（已截断）'
    prefix = lead or (
        '【飞书资料】以下由服务器用当前用户已授权的飞书 CLI 读取。'
        '请根据这些内容总结，禁止声称自己没有飞书 CLI、没有权限，或对话只在本地。'
    )
    return prefix + '\n' + body


def _clip(text: str) -> str:
    body = (text or '').strip()
    if len(body) > _MAX_DIGEST:
        return body[:_MAX_DIGEST] + '\n…（已截断）'
    return body


def task_lines_from_payload(payload: dict) -> list[str]:
    """从 CLI JSON 里抽出未完成任务的标题和截止时间。"""
    lines: list[str] = []
    seen: set[str] = set()

    def walk(value, depth: int = 0) -> None:
        if depth > 6 or len(lines) >= _MAX_TASKS:
            return
        if isinstance(value, dict):
            summary = value.get('summary') or value.get('title')
            if isinstance(summary, str) and summary.strip() and summary.strip() not in seen:
                done = value.get('completed')
                if done is None:
                    done = value.get('completed_at') or value.get('complete_time')
                if done is True or (done and str(done) not in ('0', '0.0', 'None', 'False', 'false')):
                    return
                seen.add(summary.strip())
                due = _due_text(
                    value.get('due')
                    or value.get('due_at')
                    or value.get('due_time')
                    or value.get('deadline')
                )
                lines.append(f'- {summary.strip()}' + (f'（截止 {due}）' if due else ''))
            for item in value.values():
                walk(item, depth + 1)
        elif isinstance(value, list):
            for item in value[:40]:
                walk(item, depth + 1)

    walk(payload or {})
    return lines[:_MAX_TASKS]


def mention_lines_from_payload(payload: dict) -> list[str]:
    lines: list[str] = []
    seen: set[str] = set()

    def walk(value, depth: int = 0) -> None:
        if depth > 6 or len(lines) >= _MAX_MENTIONS:
            return
        if isinstance(value, dict):
            content = value.get('content')
            if isinstance(content, str) and content.strip():
                text = plain_message(content)
                sender = value.get('sender') if isinstance(value.get('sender'), dict) else {}
                name = str((sender or {}).get('name') or '').strip()
                when = str(value.get('create_time') or '').strip()
                chat = str(value.get('chat_name') or value.get('chat_title') or '').strip()
                key = f'{when}|{name}|{text}'
                if text and key not in seen:
                    seen.add(key)
                    where = f'{chat} ' if chat else ''
                    who = f'{name}: ' if name else ''
                    lines.append(f'- {where}{when} {who}{text}'.strip())
            for item in value.values():
                walk(item, depth + 1)
        elif isinstance(value, list):
            for item in value[:40]:
                walk(item, depth + 1)

    walk(payload or {})
    return lines[:_MAX_MENTIONS]


def _due_text(value) -> str:
    if isinstance(value, dict):
        for key in ('timestamp', 'time', 'datetime', 'date'):
            text = str(value.get(key) or '').strip()
            if text and text not in ('0', '0.0'):
                return text
        return ''
    text = str(value or '').strip()
    return '' if text in ('', '0', 'None') else text


def _scope_denied(message: str) -> bool:
    return bool(_SCOPE_RE.search(message or ''))


def _cli():
    from django.conf import settings

    from .lark_cli import LarkCli

    return LarkCli(
        binary=getattr(settings, 'LARK_CLI_BIN', 'lark-cli'),
        config_root=settings.LARK_CLI_CONFIG_ROOT,
        app_id=getattr(settings, 'FEISHU_APP_ID', ''),
        app_secret=getattr(settings, 'FEISHU_APP_SECRET', ''),
        scopes=getattr(settings, 'LARK_CLI_SCOPES', ''),
    )


def _open_id_for(user) -> str:
    from .models import UserProfile

    profile = UserProfile.objects.filter(user=user).only('lark_open_id').first()
    if profile is None:
        return ''
    return (profile.lark_open_id or '').strip()


def _failure_block(reason: str) -> str:
    return (
        '【飞书资料】读取未成功。请用下面这句话向用户说明，'
        '不要改成「我没有飞书 CLI」或「没有权限访问飞书」。\n'
        + reason
    )


def _run_json(cli, open_id: str, args: list[str]) -> tuple[dict | None, str]:
    from .lark_cli import LarkCliError, parse_cli_json, user_facing_cli_error

    try:
        result = cli.run_as_user(open_id, args, timeout=40)
    except LarkCliError as exc:
        return None, exc.message
    if result.returncode != 0:
        return None, user_facing_cli_error(result.stdout, result.stderr)
    return parse_cli_json(result.stdout), ''


def _user_name(cli, open_id: str) -> str:
    from .lark_cli import identity_from_config

    _open_id, name = identity_from_config(cli.user_dir(open_id))
    return name or '当前用户'


def _section(title: str, lines: list[str], empty: str) -> str:
    body = '\n'.join(lines).strip() or empty
    return f'【{title}】\n{body}'


def fetch_recent_chat_digest(user) -> str:
    open_id = _open_id_for(user)
    if not open_id:
        return _failure_block('当前账号还没有完成飞书登录，请先点「飞书登录」授权后再试。')
    cli = _cli()
    user_name = _user_name(cli, open_id)
    now = datetime.now().astimezone()
    start = (now - timedelta(days=_LOOKBACK_DAYS)).isoformat(timespec='seconds')

    tasks, task_error = _run_json(
        cli,
        open_id,
        ['task', '+get-my-tasks', '--complete=false', '--page-limit', '5', '--json'],
    )
    mentions, mention_error = _run_json(
        cli,
        open_id,
        [
            'im', '+messages-search',
            '--is-at-me',
            '--start', start,
            '--page-size', str(_MAX_MENTIONS),
            '--no-reactions',
            '--json',
        ],
    )
    background = _background_chats(cli, open_id, start)

    task_lines = task_lines_from_payload(tasks or {})
    if task_error and _scope_denied(task_error):
        task_body = ['- 还没授权读取任务。请重新点一次「飞书登录」，之后就能列出分配给你的待办。']
    elif task_error:
        task_body = [f'- 待办暂时没读到：{task_error}']
    else:
        task_body = task_lines

    mention_lines = mention_lines_from_payload(mentions or {})
    if mention_error and _scope_denied(mention_error):
        mention_body = ['- 还没授权搜索 @我 的消息。请重新点一次「飞书登录」。']
    elif mention_error:
        mention_body = [f'- @我 的消息暂时没读到：{mention_error}']
    else:
        mention_body = mention_lines

    lead = (
        f'【飞书资料】当前用户是「{user_name}」。'
        '下面由服务器用该用户已授权的飞书 CLI 分成三类读取。'
        '回答必须先写「现在建议你处理」和「待处理」，这两类只来自「分配给我的未完成待办」和「@我的消息」。'
        '「群里其他人的消息」不是该用户的待办，禁止当成他要做的事。'
        '禁止声称看不到哪些跟用户有关、没有飞书 CLI，或编造组织架构权限。'
        '某一类若写了需要重新登录，只转述这一句。'
    )
    body = '\n\n'.join((
        _section('分配给我的未完成待办', task_body, '- 没有分配给你、尚未完成的飞书任务。'),
        _section('@我的消息', mention_body, f'- 最近 {_LOOKBACK_DAYS} 天没有 @你 的消息。'),
        _section('群里其他人的消息，不是你的待办', background, '- 最近没有其他群消息摘录。'),
    ))
    return _clip(lead + '\n' + body)


def _background_chats(cli, open_id: str, start: str) -> list[str]:
    listed, error = _run_json(
        cli,
        open_id,
        [
            'im', '+chat-list',
            '--types', 'p2p,group',
            '--sort', 'active_time',
            '--page-size', str(_MAX_CHATS),
            '--json',
        ],
    )
    if error or not listed:
        return []
    chats = (listed.get('data') or {}).get('chats') or []
    lines: list[str] = []
    for chat in chats[:_MAX_CHATS]:
        if not isinstance(chat, dict):
            continue
        chat_id = str(chat.get('chat_id') or '').strip()
        if not chat_id:
            continue
        result, msg_error = _run_json(
            cli,
            open_id,
            [
                'im', '+chat-messages-list',
                '--chat-id', chat_id,
                '--start', start,
                '--page-size', str(_MAX_MESSAGES),
                '--no-reactions',
                '--order', 'desc',
                '--json',
            ],
        )
        if msg_error or not result:
            continue
        name = str(chat.get('name') or '未命名会话').strip() or '未命名会话'
        messages = (result.get('data') or {}).get('messages') or []
        for message in messages:
            if not isinstance(message, dict) or message.get('deleted'):
                continue
            text = plain_message(str(message.get('content') or ''))
            if not text:
                continue
            sender = message.get('sender') if isinstance(message.get('sender'), dict) else {}
            who = str((sender or {}).get('name') or '未知').strip() or '未知'
            when = str(message.get('create_time') or '').strip()
            lines.append(f'- {name} / {when} {who}: {text}')
    return lines


def attach_lark_material(user, content: str, scope_hint: str, history=()) -> str:
    if not wants_lark_material(content, history):
        return scope_hint
    block = fetch_recent_chat_digest(user)
    return f'{scope_hint}\n{block}'.strip() if scope_hint else block
