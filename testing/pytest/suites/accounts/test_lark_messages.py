from backend.apps.accounts.lark_messages import (
    mention_lines_from_payload,
    plain_message,
    render_chat_digest,
    task_lines_from_payload,
    wants_lark_material,
    wants_recent_lark_messages,
)


def test_wants_recent_lark_messages_matches_summary_request():
    assert wants_recent_lark_messages('用飞书 CLI 看我最近一天的聊天记录并总结')
    assert not wants_recent_lark_messages('帮我生成这个接口的用例')


def test_plain_message_hides_image_token():
    text = plain_message('你好 ![Image](img_v3_secret) 在吗')
    assert 'img_v3' not in text
    assert '[图片]' in text
    assert '你好' in text


def test_render_chat_digest_includes_lines_and_forbids_denial():
    digest = render_chat_digest(
        [{'name': '项目群', 'lines': ['- 19:00 张三: 今晚发版']}],
        empty_note='最近一天没有读到新的聊天消息。',
    )
    assert '项目群' in digest
    assert '今晚发版' in digest
    assert '没有飞书 CLI' in digest


def test_render_chat_digest_uses_empty_note():
    digest = render_chat_digest([], empty_note='最近一天没有读到新的聊天消息。')
    assert '没有读到新的聊天消息' in digest


def test_followup_about_me_still_reads_lark_when_previous_turn_did():
    history = (('user', '用飞书看我最近的待办'), ('assistant', '好的'))
    assert wants_lark_material('那你看不到哪些事跟我有关吗', history)
    assert not wants_lark_material('帮我生成这个接口的用例', history)


def test_task_lines_skip_completed_and_mentions_keep_sender():
    tasks = task_lines_from_payload({
        'data': {
            'tasks': [
                {'summary': '回复客户报价', 'due': {'timestamp': '2026-11-18 18:00'}},
                {'summary': '已经做完的任务', 'completed_at': '1'},
            ]
        }
    })
    assert tasks == ['- 回复客户报价（截止 2026-11-18 18:00）']
    real = task_lines_from_payload({
        'data': {
            'items': [
                {'summary': '确认发版', 'completed': False, 'due_at': '2026-11-18 18:00'},
                {'summary': '已关闭', 'completed': True, 'due_at': '2026-11-01 09:00'},
            ]
        }
    })
    assert real == ['- 确认发版（截止 2026-11-18 18:00）']
    mentions = mention_lines_from_payload({
        'data': {
            'messages': [
                {
                    'content': '请看一下这个单',
                    'create_time': '2026-11-17 10:00',
                    'chat_name': '订单群',
                    'sender': {'name': '李四'},
                }
            ]
        }
    })
    assert mentions == ['- 订单群 2026-11-17 10:00 李四: 请看一下这个单']
