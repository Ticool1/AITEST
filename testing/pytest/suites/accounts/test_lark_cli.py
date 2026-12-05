import json
from pathlib import Path

import pytest

from backend.apps.accounts.lark_cli import (
    LarkCli,
    LarkCliError,
    identity_from_config,
    parse_cli_json,
    redact_secrets,
    user_facing_cli_error,
)


def test_parse_cli_json_uses_last_object():
    text = 'warn: something\n{"verification_url": "https://feishu.cn/a", "device_code": "dc"}\n'
    assert parse_cli_json(text)['device_code'] == 'dc'


def test_redact_secrets_removes_app_secret():
    assert 's3cret' not in redact_secrets('failed s3cret', 's3cret')


def test_identity_from_config(tmp_path: Path):
    (tmp_path / 'config.json').write_text(
        json.dumps({'apps': [{'users': [{'userOpenId': 'ou_1', 'userName': '小亿'}]}]}),
        encoding='utf-8',
    )
    assert identity_from_config(tmp_path) == ('ou_1', '小亿')


def test_success_log_is_not_shown_as_failure():
    message = user_facing_cli_error('', '[lark-cli] device-flow: token response received')
    assert 'token response received' not in message
    assert '飞书授权失败' in message


def test_invalid_device_code_is_translated():
    raw = '{"ok": false, "error": {"message": "authorization failed: The device_code is invalid."}}'
    assert user_facing_cli_error(raw, '') == '授权已失效，请重新点击飞书登录'


def test_pending_id_rejects_path_traversal(tmp_path: Path):
    cli = LarkCli('lark-cli', tmp_path, 'app', 'secret')
    with pytest.raises(LarkCliError):
        cli.pending_dir('../outside')
