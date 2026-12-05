"""助手回复面向用户的说明文字清洗（与前端 parseCaseJson 规则一致）。"""
from __future__ import annotations

import re

from .case_schema import CASE_JSON_BLOCK_RE, extract_case_json_block

_TECH_LINE_RE = re.compile(
    r'responseAssert|responseSummary|requestParams|extractData|preCase|case-json|'
    r'Header|Cookie|Bearer|字段规则|严格遵循|落库|OpenAPI|Swagger|Apifox|Postman|'
    r'探针|平台注入|均为空\s*\{\}|内部约定|变量依赖|接口清单|'
    r'不输出\s*case|未输出\s*case|无需输出|因为本轮|轻松闲聊|轻松互动|'
    r'剥离|省略|典型请求|可执行|独立运行|无变量|按规范|合理默认|路径[、,]方法|'
    r'各用例|根据您提供|根据你提供|文档.*生成|含路径|域名',
    re.IGNORECASE,
)

_META_PAREN_RE = [
    re.compile(r'[（(][^）)]*不输出[^）)]*case-json[^）)]*[）)]', re.IGNORECASE),
    re.compile(r'[（(][^）)]*case-json[^）)]*不输出[^）)]*[）)]', re.IGNORECASE),
    re.compile(r'[（(][^）)]*本轮[^）)]*(?:闲聊|互动|寒暄)[^）)]*[）)]', re.IGNORECASE),
]

# 有 case-json 时：说明里出现任一即视为「过程复述」，整段丢弃
_TECH_PREAMBLE_WHEN_HAS_CASES = re.compile(
    r'剥离|省略\s*Header|典型请求参数|可执行|独立运行|无变量依赖|变量依赖|'
    r'按规范|合理默认|路径[、,]方法|各用例已|已为.{0,20}接口|'
    r'生成.{0,12}用例|OpenAPI|Swagger|Apifox|根据您提供的|根据你提供的',
    re.IGNORECASE,
)

_ALLOWED_BRIEF_INTRO = re.compile(
    r'^(好的[，,。\s]*)?(用例已)?(生成|更新)?[，,。\s]*(见下方|如下|如下方|见下)(用例|卡片)?[。．.!~～\s]*$',
    re.IGNORECASE,
)


def _strip_meta_parens(text: str) -> str:
    for pat in _META_PAREN_RE:
        text = pat.sub('', text)
    return text


def sanitize_assistant_intro(intro: str, *, has_cases: bool) -> str:
    text = _strip_meta_parens((intro or '').strip())
    if not text:
        return ''

    lines = []
    for line in text.split('\n'):
        t = line.strip()
        if not t:
            lines.append('')
            continue
        if _TECH_LINE_RE.search(line):
            continue
        lines.append(line)
    text = '\n'.join(lines).strip()
    text = re.sub(r'\n{3,}', '\n\n', text)

    if not has_cases:
        return text

    if _TECH_PREAMBLE_WHEN_HAS_CASES.search(text):
        return ''
    if _ALLOWED_BRIEF_INTRO.match(text):
        return text
    # 有卡片时长说明若仍含分号罗列或多句过程描述，丢弃
    if '；' in text and _TECH_LINE_RE.search(text):
        return ''
    if len(text) > 48 and _TECH_LINE_RE.search(text):
        return ''
    return text


def scrub_assistant_reply_text(text: str) -> str:
    """保留 case-json，仅清洗其前的用户可见说明。"""
    raw = (text or '').strip()
    if not raw:
        return raw

    data = extract_case_json_block(raw)
    has_cases = bool(data and isinstance(data.get('cases'), list) and data['cases'])

    match = CASE_JSON_BLOCK_RE.search(raw)
    if match:
        intro = raw[: match.start()].strip()
        tail = raw[match.start() :].strip()
    else:
        start = raw.find('{"cases"')
        if start < 0:
            return sanitize_assistant_intro(raw, has_cases=has_cases) if not has_cases else raw
        intro = raw[:start].strip()
        tail = raw[start:].strip()

    clean_intro = sanitize_assistant_intro(intro, has_cases=has_cases)
    if not clean_intro:
        return tail
    return f'{clean_intro}\n\n{tail}'.strip()
