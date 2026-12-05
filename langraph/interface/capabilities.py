"""对话可引用的 Agent、技能和插件。"""
from __future__ import annotations

import re
from dataclasses import dataclass

_MENTION_RE = re.compile(r'(?<![\w@])@([^\s@，。,.!！?？:：;；]{1,32})')
_NON_INTERFACE_CASE_RE = re.compile(r'功能用例|功能测试用例|性能测试|性能方案|性能脚本|压测')
_INTERFACE_CASE_RE = re.compile(
    r'接口用例|接口测试|curl|swagger|openapi|apifox|postman',
    re.I,
)

_KIND_LABELS = {
    'agent': 'Agent',
    'skill': '技能',
    'plugin': '插件',
}


@dataclass(frozen=True)
class Capability:
    id: str
    kind: str
    name: str
    aliases: tuple[str, ...]
    summary: str
    instruction: str

    @property
    def kind_label(self) -> str:
        return _KIND_LABELS.get(self.kind, self.kind)


CAPABILITIES: tuple[Capability, ...] = (
    Capability(
        id='general',
        kind='agent',
        name='通用助手',
        aliases=('通用助手', '问答'),
        summary='像问答 AI 一样回答各类问题，不限定在接口用例。',
        instruction=(
            '本轮按通用助手回答。直接完成用户的问题，可以是解释、写作、方案、步骤或代码。'
            '不要改口成「只能生成接口用例」。除非用户明确要求接口用例，否则禁止 case-json。'
        ),
    ),
    Capability(
        id='interface-case',
        kind='skill',
        name='接口用例',
        aliases=('接口用例', '接口测试'),
        summary='把 cURL、Swagger 或文字描述整理成可执行的接口用例。',
        instruction=(
            '本轮启用技能「接口用例」。用户要生成或修改接口用例时输出 case-json，'
            '说明保持简短。不要把功能步骤或性能方案塞进 case-json。'
        ),
    ),
    Capability(
        id='functional-case',
        kind='skill',
        name='功能用例',
        aliases=('功能用例', '功能测试'),
        summary='编写功能测试用例：前置条件、步骤和预期结果。',
        instruction=(
            '本轮启用技能「功能用例」。用自然语言写出功能测试用例，包含标题、前置条件、步骤和预期结果。'
            '禁止 case-json，不要改口成接口用例或让用户自己去写。'
        ),
    ),
    Capability(
        id='performance-plan',
        kind='skill',
        name='性能方案',
        aliases=('性能方案', '性能测试', '性能脚本'),
        summary='设计性能场景、指标和压测思路。',
        instruction=(
            '本轮启用技能「性能方案」。给出场景、并发、指标、关注点和脚本思路。'
            '禁止 case-json，不要拒绝展开。'
        ),
    ),
    Capability(
        id='lark',
        kind='plugin',
        name='飞书',
        aliases=('飞书', '飞书CLI', 'lark'),
        summary='结合飞书资料总结聊天记录或云文档。',
        instruction=(
            '本轮启用插件「飞书」。若附带【飞书资料】，先列出分配给用户的未完成待办和 @用户 的消息，'
            '并说明现在建议处理什么。群里其他人的消息单独放在「跟你无关」里。'
            '没有资料时不要编造。禁止 case-json。'
        ),
    ),
)

_ALIAS_INDEX: tuple[tuple[str, Capability], ...] = tuple(
    sorted(
        ((alias, cap) for cap in CAPABILITIES for alias in (cap.name, *cap.aliases)),
        key=lambda item: len(item[0]),
        reverse=True,
    )
)


def capability_catalog() -> list[dict[str, str]]:
    return [
        {
            'id': cap.id,
            'kind': cap.kind,
            'kindLabel': cap.kind_label,
            'name': cap.name,
            'summary': cap.summary,
        }
        for cap in CAPABILITIES
    ]


def parse_mentions(text: str) -> list[Capability]:
    """按出现顺序解析 @名称，同一能力只保留一次。"""
    found: list[Capability] = []
    seen: set[str] = set()
    for match in _MENTION_RE.finditer(text or ''):
        token = match.group(1)
        for alias, cap in _ALIAS_INDEX:
            if token == alias or token.startswith(alias):
                if cap.id not in seen:
                    found.append(cap)
                    seen.add(cap.id)
                break
    return found


def build_citation_hint(cited: list[Capability]) -> str:
    if not cited:
        return ''
    lines = ['【内部-勿写入用户可见说明】本轮用户用 @ 引用了以下能力，按对应指令回答：']
    for cap in cited:
        lines.append(f'- {cap.kind_label}「{cap.name}」：{cap.instruction}')
    return '\n'.join(lines)


def blocks_interface_case_json(text: str) -> bool:
    """功能用例、性能方案、通用问答不应走接口 case-json。"""
    cited = parse_mentions(text)
    ids = {cap.id for cap in cited}
    if 'interface-case' in ids:
        return False
    if ids & {'functional-case', 'performance-plan', 'general', 'lark'}:
        return True
    raw = text or ''
    return bool(_NON_INTERFACE_CASE_RE.search(raw) and not _INTERFACE_CASE_RE.search(raw))
