"""在服务器上调用 lark-cli。每个飞书用户使用独立配置目录。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

_PENDING_ID = re.compile(r'^[A-Za-z0-9_-]{20,80}$')
_OPEN_ID = re.compile(r'^[A-Za-z0-9_-]{1,128}$')


class LarkCliError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def parse_cli_json(text: str) -> dict:
    """从 CLI 输出里取出最后一个 JSON 对象。"""
    raw = (text or '').strip()
    if not raw:
        return {}
    start = raw.rfind('{')
    while start >= 0:
        try:
            value = json.loads(raw[start:])
        except json.JSONDecodeError:
            start = raw.rfind('{', 0, start)
            continue
        if isinstance(value, dict):
            return value
        start = raw.rfind('{', 0, start)
    return {}


def user_facing_cli_error(stdout: str, stderr: str) -> str:
    """把 CLI 输出收成给页面看的一句话。进度日志不是失败原因。"""
    for text in (stdout, stderr):
        payload = parse_cli_json(text)
        err = payload.get('error')
        if isinstance(err, dict):
            message = str(err.get('message') or '').strip()
            if message:
                return _friendly_cli_message(message)
        message = str(payload.get('message') or '').strip()
        if message and not message.startswith('[lark-cli]'):
            return _friendly_cli_message(message)
    lines = []
    for text in (stderr, stdout):
        for line in (text or '').splitlines():
            line = line.strip()
            if not line or line.startswith('[lark-cli]'):
                continue
            lines.append(line)
    if lines:
        return _friendly_cli_message(lines[-1])
    return '飞书授权失败，请重新点击飞书登录'


def _friendly_cli_message(message: str) -> str:
    lower = message.lower()
    if 'device_code is invalid' in lower or 'device code expired' in lower:
        return '授权已失效，请重新点击飞书登录'
    if 'token response received' in lower:
        return '飞书授权已完成，请重新点击飞书登录'
    if 'access_denied' in lower or 'denied by user' in lower:
        return '已取消飞书授权'
    return message[:300]


def redact_secrets(text: str, *secrets: str) -> str:
    cleaned = text or ''
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, '***')
    cleaned = re.sub(r'(?i)(app[_-]?secret["\s:=]+)[^\s,"\']+', r'\1***', cleaned)
    return cleaned.strip()


def identity_from_config(config_dir: Path) -> tuple[str, str]:
    path = config_dir / 'config.json'
    if not path.is_file():
        return '', ''
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return '', ''
    apps = data.get('apps') if isinstance(data, dict) else None
    if not isinstance(apps, list):
        return '', ''
    for app in apps:
        if not isinstance(app, dict):
            continue
        users = app.get('users') or app.get('Users') or []
        if not isinstance(users, list):
            continue
        for user in users:
            if not isinstance(user, dict):
                continue
            open_id = str(user.get('userOpenId') or user.get('openId') or '').strip()
            name = str(user.get('userName') or user.get('name') or '').strip()
            if open_id:
                return open_id, name
    return '', ''


def _check_pending_id(pending_id: str) -> str:
    value = (pending_id or '').strip()
    if not _PENDING_ID.match(value):
        raise LarkCliError('登录会话无效')
    return value


def _check_open_id(open_id: str) -> str:
    value = (open_id or '').strip()
    if not _OPEN_ID.match(value):
        raise LarkCliError('飞书用户标识无效')
    return value


_inflight_login: set[str] = set()
_inflight_lock = threading.Lock()


# 只读：文档正文、搜索文档、会话列表、会话消息、搜索消息。
# 不用 --domain。按域登录会把该域在 CLI 里登记的读写权限全部拿去申请。
DEFAULT_SCOPES = ' '.join((
    'docx:document:readonly',
    'search:docs:read',
    'im:chat:read',
    'im:message:readonly',
    'search:message',
    'task:task:read',
    'im:feed.flag:read',
))


class LarkCli:
    def __init__(self, binary: str, config_root: Path, app_id: str, app_secret: str, scopes: str = DEFAULT_SCOPES):
        self.binary = (binary or 'lark-cli').strip() or 'lark-cli'
        self.config_root = Path(config_root)
        self.app_id = (app_id or '').strip()
        self.app_secret = app_secret or ''
        self.scopes = (scopes or DEFAULT_SCOPES).strip() or DEFAULT_SCOPES

    def ensure_configured(self) -> None:
        if not self.app_id or not self.app_secret:
            raise LarkCliError('服务器未配置飞书应用，请先填写 FEISHU_APP_ID 和 FEISHU_APP_SECRET')

    def pending_dir(self, pending_id: str) -> Path:
        return self.config_root / 'pending' / _check_pending_id(pending_id)

    def user_dir(self, open_id: str) -> Path:
        return self.config_root / 'users' / _check_open_id(open_id)

    def _resolve_binary(self) -> str:
        found = shutil.which(self.binary) or self.binary
        exe = Path(found).resolve()
        bundled = exe.parent / 'node_modules' / '@larksuite' / 'cli' / 'bin' / 'lark-cli.exe'
        if bundled.is_file():
            return str(bundled)
        return str(exe)

    def _env(self, config_dir: Path) -> dict[str, str]:
        env = os.environ.copy()
        env['LARKSUITE_CLI_CONFIG_DIR'] = str(config_dir)
        return env

    def _run(self, config_dir: Path, args: list[str], *, stdin: str = '', timeout: int = 90) -> subprocess.CompletedProcess:
        config_dir.mkdir(parents=True, exist_ok=True)
        executable = self._resolve_binary()
        try:
            return subprocess.run(
                [executable, *args],
                input=stdin,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout,
                env=self._env(config_dir),
                check=False,
            )
        except FileNotFoundError as exc:
            raise LarkCliError('服务器未安装飞书 CLI（lark-cli）') from exc
        except subprocess.TimeoutExpired as exc:
            raise LarkCliError('飞书 CLI 响应超时') from exc

    def init_app(self, config_dir: Path) -> None:
        self.ensure_configured()
        result = self._run(
            config_dir,
            ['config', 'init', '--app-id', self.app_id, '--app-secret-stdin', '--brand', 'feishu'],
            stdin=self.app_secret + '\n',
        )
        if result.returncode != 0:
            detail = redact_secrets(result.stderr or result.stdout, self.app_secret)
            raise LarkCliError(detail or '飞书应用初始化失败')

    def begin_login(self, pending_id: str) -> dict:
        config_dir = self.pending_dir(pending_id)
        with _inflight_lock:
            _inflight_login.add(pending_id)
        if config_dir.exists():
            shutil.rmtree(config_dir, ignore_errors=True)
        try:
            self.init_app(config_dir)
        except Exception:
            with _inflight_lock:
                _inflight_login.discard(pending_id)
            raise
        result = self._run(
            config_dir,
            ['auth', 'login', '--scope', self.scopes, '--no-wait', '--json'],
            timeout=60,
        )
        payload = parse_cli_json(result.stdout)
        url = str(payload.get('verification_url') or '').strip()
        device_code = str(payload.get('device_code') or '').strip()
        if result.returncode != 0 or not url or not device_code:
            with _inflight_lock:
                _inflight_login.discard(pending_id)
            detail = user_facing_cli_error(result.stdout, result.stderr)
            raise LarkCliError(redact_secrets(detail, self.app_secret, device_code))
        expires_in = int(payload.get('expires_in') or 300)
        meta = {
            'device_code': device_code,
            'expires_in': expires_in,
        }
        (config_dir / 'session.json').write_text(json.dumps(meta), encoding='utf-8')
        (config_dir / 'status.json').write_text(json.dumps({'state': 'pending'}), encoding='utf-8')
        thread = threading.Thread(
            target=self._complete_login,
            args=(config_dir, device_code, max(expires_in, 30) + 30),
            daemon=True,
            name=f'lark-login-{pending_id[:8]}',
        )
        thread.start()
        return {'verification_url': url, 'expires_in': expires_in}

    def _complete_login(self, config_dir: Path, device_code: str, timeout: int) -> None:
        pending_id = config_dir.name
        try:
            self._finish_device_login(config_dir, device_code, timeout)
        finally:
            with _inflight_lock:
                _inflight_login.discard(pending_id)

    def _finish_device_login(self, config_dir: Path, device_code: str, timeout: int) -> None:
        try:
            result = self._run(
                config_dir,
                ['auth', 'login', '--device-code', device_code, '--json'],
                timeout=timeout,
            )
        except LarkCliError as exc:
            self._write_status(config_dir, {'state': 'error', 'message': exc.message})
            return
        open_id, name = identity_from_config(config_dir)
        if result.returncode != 0 and not open_id:
            detail = redact_secrets(
                user_facing_cli_error(result.stdout, result.stderr),
                self.app_secret,
                device_code,
            )
            self._write_status(config_dir, {'state': 'error', 'message': detail})
            return
        if not open_id:
            payload = parse_cli_json(result.stdout)
            open_id = str(payload.get('userOpenId') or payload.get('openId') or '').strip()
            name = str(payload.get('userName') or payload.get('name') or name).strip()
        if not open_id:
            self._write_status(config_dir, {'state': 'error', 'message': '飞书授权完成，但没有返回用户标识'})
            return
        try:
            self._adopt_user_dir(config_dir, open_id)
        except (OSError, LarkCliError):
            self._write_status(config_dir, {'state': 'error', 'message': '保存飞书登录目录失败'})
            return
        self._write_status(config_dir, {'state': 'ok', 'open_id': open_id, 'name': name})

    def _adopt_user_dir(self, pending_dir: Path, open_id: str) -> None:
        target = self.user_dir(open_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target)
        # 授权结果先留在 pending，用户目录只复制 config.json，避免把 device code 一起搬走。
        target.mkdir(parents=True, exist_ok=True)
        config_file = pending_dir / 'config.json'
        if config_file.is_file():
            shutil.copy2(config_file, target / 'config.json')

    def _write_status(self, config_dir: Path, payload: dict) -> None:
        path = config_dir / 'status.json'
        tmp = config_dir / 'status.json.tmp'
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        tmp.replace(path)

    def read_status(self, pending_id: str) -> dict:
        path = self.pending_dir(pending_id) / 'status.json'
        if not path.is_file():
            raise LarkCliError('登录会话不存在或已过期')
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise LarkCliError('登录状态损坏') from exc
        if not isinstance(data, dict):
            return {'state': 'error', 'message': '登录状态损坏'}
        if data.get('state') == 'pending':
            with _inflight_lock:
                alive = pending_id in _inflight_login
            if not alive:
                return {'state': 'error', 'message': '授权已中断，请重新点击飞书登录'}
        return data

    def run_as_user(self, open_id: str, args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess:
        """以该用户身份执行 lark-cli。args 不要自己再加 --as。"""
        config_dir = self.user_dir(open_id)
        if not (config_dir / 'config.json').is_file():
            raise LarkCliError('该用户还没有完成飞书授权')
        return self._run(config_dir, [*args, '--as', 'user'], timeout=timeout)
