"""识别用户是否仅需确认、暂不生成/探针用例，以及是否要求用例串联参数化。"""
from __future__ import annotations

import re

_IMPORT_HEADER_RE = re.compile(
    r'【(?:Swagger(?:\s*/\s*OpenAPI)?(?:\s*导入)?|Apifox\s*(?:导出|导入)|'
    r'Postman(?:\s*Collection)?(?:\s*导入)?)：',
    re.I,
)

_SKIP_ENRICH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r'(?:不用|不要|先不用|不需要|无需|暂不|别)(?:写|生成|产出|补充)?(?:任何)?用例',
        re.I,
    ),
    re.compile(r'(?:不要|不需要|无需)(?:做任何)?处理', re.I),
    re.compile(r'(?:只要|仅需|仅|只)(?:回复|确认|应答|回我)', re.I),
    re.compile(r'回复.{0,12}?收到|收到(?:就)?行|回复我收到', re.I),
    re.compile(r'(?:别|不要|无需)(?:解析|分析|读取).{0,8}?接口', re.I),
)

_CHAINING_INTENT_RE = re.compile(
    r'前置|依赖|串联|关联(?:用例)?|参数化|数据提取|extract|preCase|'
    r'先.{0,8}再|上一步|上一条|前面.{0,6}(?:返回|响应|结果)|'
    r'引用.{0,6}用例|流程用例|链路|后置用例|'
    r'用(?:前面|上一个|前置).*(?:id|ID|token)',
    re.I,
)

_CASE_JSON_INTENT_RE = re.compile(
    r'curl|swagger|openapi|apifox|postman|生成.{0,6}用例|写.{0,6}用例|补充.{0,6}用例|'
    r'解析.{0,8}接口|导入.{0,6}接口|按(上文|上面|刚才)|继续.{0,6}改|'
    r'改.{0,8}(标题|用例|参数|断言)|修改.{0,8}(标题|用例|参数|断言)|'
    r'接口描述|用例列表|用例\s*#?\d+',
    re.I,
)

_CASE_GEN_VERBS_RE = re.compile(
    r'生成.{0,6}用例|写.{0,6}用例|补充.{0,6}用例|'
    r'改.{0,8}(标题|用例|参数|断言)|修改.{0,8}(标题|用例|参数|断言)|'
    r'调试.{0,6}用例|导入|解析.{0,8}接口|继续.{0,6}改',
    re.I,
)

_OTHER_TOPIC_RE = re.compile(
    r'飞书|聊天记录|云文档|知识库|lark[-\s]?cli',
    re.I,
)

_QA_SIGNAL_RE = re.compile(
    r'(?:为什么|为何|怎么回事|怎么理解|如何理解|什么是|啥是|什么意思|'
    r'有什么区别|区别是|原理是|解释一下|介绍一下|能否|可以吗|是不是|'
    r'有没有问题|会不会|对吗|正确吗|什么(?:原因|问题)|啥原因|怎么办)',
    re.I,
)

# 追问探针/接口报错、复述错误信息（无「生成用例」等动作词）
_FOLLOWUP_ERROR_QA_RE = re.compile(
    r'(?:还是|仍然|依然|依旧|怎么还|为啥还|为何还|又说|又报).{0,24}'
    r'(?:无效|失败|报错|错误|不对|不行|不通过)|'
    r'(?:无效|失败|报错|错误|不对|不行|不通过).{0,24}'
    r'(?:还是|仍然|依然|依旧)|'
    r'(?:格式|参数|字段|校验).{0,12}(?:无效|不对|错误|有问题|不通过)',
    re.I,
)

_ERROR_DISCUSSION_RE = re.compile(
    r'无效|失败|报错|错误|不对|不通过|校验失败|异常|'
    r'(?:code|msg)\s*[:：]?\s*\d+',
    re.I,
)

_CONTINUATION_RE = re.compile(r'还是|仍然|依旧|依然|怎么还|又|再说', re.I)


def extract_user_turn_for_intent(content: str) -> str:
    """从发送正文提取用户手写说明（去掉导入文档块）。"""
    text = (content or '').strip()
    if not text:
        return ''
    m = _IMPORT_HEADER_RE.search(text)
    if m and m.start() > 0:
        return text[: m.start()].strip()
    doc_idx = text.find('文档内容：')
    if doc_idx > 0:
        return text[:doc_idx].strip()
    return text


def user_requests_case_chaining(user_message: str) -> bool:
    """用户本轮是否明确要求用例串联、前置依赖或参数化。"""
    turn = extract_user_turn_for_intent(user_message) or (user_message or '').strip()
    return bool(_CHAINING_INTENT_RE.search(turn))


def is_qa_without_case_intent(user_message: str) -> bool:
    """专业问答 / 概念解释 / 追问原因等，不应生成 case-json。"""
    raw = (user_message or '').strip()
    if not raw:
        return False
    if _IMPORT_HEADER_RE.search(raw):
        return False
    if '文档内容：' in raw and ('```' in raw or '{' in raw):
        return False
    text = extract_user_turn_for_intent(raw) or raw
    if _CASE_JSON_INTENT_RE.search(text):
        return False
    if _CASE_GEN_VERBS_RE.search(text):
        return False
    if _OTHER_TOPIC_RE.search(text):
        return True
    if _QA_SIGNAL_RE.search(text):
        return True
    if _FOLLOWUP_ERROR_QA_RE.search(text):
        return True
    if re.search(r'[?？]\s*$', text.strip()):
        return True
    # 短句复述/讨论接口报错，无生成用例动作词 → 解答，勿重新出卡
    if len(text) <= 150 and _ERROR_DISCUSSION_RE.search(text):
        return True
    if (
        len(text) <= 80
        and _CONTINUATION_RE.search(text)
        and _ERROR_DISCUSSION_RE.search(text)
    ):
        return True
    return False


def expects_interface_case_json(user_message: str, *, skip_case_enrichment: bool) -> bool:
    """本轮大概率会输出 case-json（用于流式 UI：不向用户推送原始 token）。"""
    if skip_case_enrichment:
        return False
    raw = (user_message or '').strip()
    if not raw:
        return False
    if is_qa_without_case_intent(raw):
        return False
    if _IMPORT_HEADER_RE.search(raw):
        return True
    if '文档内容：' in raw and ('```' in raw or '{' in raw):
        return True
    head = extract_user_turn_for_intent(raw)
    probe = head or raw
    return bool(_CASE_JSON_INTENT_RE.search(probe))


def should_skip_case_enrichment(user_message: str) -> bool:
    """
    用户明确表示无需写用例/仅确认收到，或仅为问答闲聊时，跳过探针与第二段断言 LLM。
    """
    if is_qa_without_case_intent(user_message):
        return True
    text = extract_user_turn_for_intent(user_message)
    if not text:
        return False
    compact = re.sub(r'\s+', '', text)
    for pat in _SKIP_ENRICH_PATTERNS:
        if pat.search(text) or pat.search(compact):
            return True
    return False
