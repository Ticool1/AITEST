from langraph.interface.capabilities import (
    blocks_interface_case_json,
    build_citation_hint,
    parse_mentions,
)


def test_parse_mentions_keeps_order_and_dedupes():
    cited = parse_mentions('先 @功能用例 再 @飞书 ，然后再提一次 @功能测试')
    assert [item.id for item in cited] == ['functional-case', 'lark']


def test_functional_request_does_not_become_interface_case():
    assert blocks_interface_case_json('功能测试用例你能写吗')
    assert blocks_interface_case_json('@功能用例 帮我写登录用例')
    assert not blocks_interface_case_json('把这段 cURL 生成接口用例')
    assert not blocks_interface_case_json('@接口用例 生成登录接口')


def test_citation_hint_names_the_capability():
    hint = build_citation_hint(parse_mentions('@性能方案'))
    assert '性能方案' in hint
    assert 'case-json' in hint
