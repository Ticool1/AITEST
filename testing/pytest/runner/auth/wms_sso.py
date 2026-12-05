# -*- coding: utf-8 -*-
"""WMS SSO 表单登录：验证码 OCR + 密码 AES + Cookie 会话。"""
from __future__ import annotations

import base64
import logging
import os
import re
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urljoin

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from common.http_client import apply_no_ssl_verify
from runner.auth.types import AuthResult

from runner.auth.secrets import resolve_auth_config_secrets

from runner.probe_auth import is_sso_login_page

logger = logging.getLogger(__name__)

_AES_KEY = b"0000000671595991"
_AES_IV = b"tdrdadq59tbss5n7"
_HIDDEN_INPUT_RE = re.compile(
    r'<input[^>]+name=["\'](?P<name>[^"\']+)["\'][^>]*value=["\'](?P<value>[^"\']*)["\']',
    re.I,
)
# K3REG 仅为登录页会话；访问 k3_ims 接口需下列应用级 Cookie 之一
_APP_COOKIE_KEYS = (
    "K3IMS_JSESSIONID",
    "K3WMS_JSESSIONID",
    "kingkooSoTicket",
    "kingkooSsoTicket",
    "userInfoToken",
)
_DEFAULT_WARMUP_PATHS = ("/k3/", "/k3_ims/", "/k3_ims/index")
_BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
_ERR_DIV_RE = re.compile(
    r'class=["\']errDiv["\'][^>]*>([^<]+)',
    re.I,
)
# 此类错误与验证码无关，重试无意义
_FATAL_LOGIN_ERROR_MARKERS = (
    "员工编码不正确",
    "员工标识",
    "密码不正确",
    "用户名不正确",
    "账号不存在",
    "账号或密码",
)
_OCR_ENGINE: Any = None
_OCR_ENGINE_BETA: Any = None


def _parse_auth_config(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        import json

        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _encrypt_password(plain: str) -> str:
    cipher = AES.new(_AES_KEY, AES.MODE_CBC, _AES_IV)
    encrypted = cipher.encrypt(pad(plain.encode("utf-8"), AES.block_size))
    return base64.b64encode(encrypted).decode("ascii")


def _get_ocr(*, beta: bool = False):
    global _OCR_ENGINE, _OCR_ENGINE_BETA
    try:
        import ddddocr  # type: ignore
    except ImportError as exc:
        raise RuntimeError("WMS SSO 需要 ddddocr：pip install ddddocr") from exc
    if beta:
        if _OCR_ENGINE_BETA is None:
            _OCR_ENGINE_BETA = ddddocr.DdddOcr(show_ad=False, beta=True)
        return _OCR_ENGINE_BETA
    if _OCR_ENGINE is None:
        _OCR_ENGINE = ddddocr.DdddOcr(show_ad=False)
    return _OCR_ENGINE


def _preprocess_captcha_image(image_bytes: bytes) -> bytes:
    try:
        from io import BytesIO

        from PIL import Image, ImageEnhance

        img = Image.open(BytesIO(image_bytes)).convert("L")
        img = ImageEnhance.Contrast(img).enhance(2.2)
        img = ImageEnhance.Sharpness(img).enhance(1.6)
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return image_bytes


def _normalize_vericode(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]", "", (text or "").strip())
    if not text:
        return ""
    # WMS 验证码多为 4 位字母数字，统一小写提高命中率
    return text[:6].lower()


def _ocr_captcha_candidates(image_bytes: bytes) -> list[str]:
    processed = _preprocess_captcha_image(image_bytes)
    seen: set[str] = set()
    candidates: list[str] = []
    for beta in (False, True):
        try:
            raw = (_get_ocr(beta=beta).classification(processed) or "").strip()
        except Exception:
            continue
        for variant in (raw, raw.lower(), raw.upper()):
            norm = _normalize_vericode(variant)
            if norm and norm not in seen:
                seen.add(norm)
                candidates.append(norm)
    return candidates


def _ocr_captcha(image_bytes: bytes) -> str:
    candidates = _ocr_captcha_candidates(image_bytes)
    if not candidates:
        raise RuntimeError("验证码 OCR 结果为空")
    return candidates[0]


def _extract_login_error(html: str) -> str:
    m = _ERR_DIV_RE.search(html or "")
    if not m:
        return ""
    return re.sub(r"\s+", " ", (m.group(1) or "").strip())


def _is_fatal_login_error(message: str) -> bool:
    text = (message or "").strip()
    if not text:
        return False
    return any(marker in text for marker in _FATAL_LOGIN_ERROR_MARKERS)


def _format_fatal_login_error(
    server_err: str,
    *,
    username: str,
    employee_code: str,
    employee_code_from_default: bool,
) -> str:
    if "员工编码" in server_err or "员工标识" in server_err:
        extra = (
            "（当前 employee_code 未单独配置，已默认使用 username；"
            "请改为浏览器登录页「员工标识」输入框中的值，与用户名可能不同）"
            if employee_code_from_default
            else "（请核对项目管理 auth_config 中的 employee_code）"
        )
        return f"WMS SSO 员工标识错误：{server_err} {extra}"
    if "密码" in server_err:
        return f"WMS SSO 密码错误：{server_err}（请核对 auth_config 的 password / 环境变量）"
    if "用户名" in server_err or "账号" in server_err:
        return f"WMS SSO 账号错误：{server_err}（请核对 auth_config 的 username）"
    return f"WMS SSO 登录失败：{server_err}"


def _needs_second_cert(session: requests.Session, base: str, username: str, *, timeout: int) -> bool:
    """浏览器登录前会调 checkSecondCert；若需二次认证则自动 SSO 无法完成。"""
    url = urljoin(base + "/", "reg/sso/checkSecondCert")
    try:
        resp = session.post(url, data={"userCode": username}, timeout=timeout)
        if resp.status_code >= 400:
            return False
        text = (resp.text or "").strip()
        if '"success":true' in text.replace(" ", "").lower():
            return True
        try:
            import json

            data = json.loads(text)
            return bool(isinstance(data, dict) and data.get("success"))
        except json.JSONDecodeError:
            return False
    except requests.RequestException:
        return False


def _browser_session_headers(base: str, *, referer: str = "") -> Dict[str, str]:
    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _extract_hidden_fields(html: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for m in _HIDDEN_INPUT_RE.finditer(html or ""):
        name = (m.group("name") or "").strip()
        if name:
            fields[name] = m.group("value") or ""
    alt_re = re.compile(
        r'<input[^>]+value=["\'](?P<value>[^"\']*)["\'][^>]+name=["\'](?P<name>[^"\']+)["\']',
        re.I,
    )
    for m in alt_re.finditer(html or ""):
        name = (m.group("name") or "").strip()
        if name and name not in fields:
            fields[name] = m.group("value") or ""
    return fields


def _cookie_header(session: requests.Session) -> str:
    return "; ".join(f"{k}={v}" for k, v in session.cookies.get_dict().items())


def _app_session_ready(session: requests.Session) -> bool:
    jar = session.cookies.get_dict()
    return any(jar.get(k) for k in _APP_COOKIE_KEYS)


def _warmup_wms_sessions(
    session: requests.Session,
    base: str,
    *,
    timeout: int,
    extra_paths: Any = None,
) -> None:
    """SSO 登录后访问业务模块入口，换取 K3IMS 等应用会话 Cookie。"""
    paths = list(extra_paths or ()) or list(_DEFAULT_WARMUP_PATHS)
    root = base.rstrip("/")
    for path in paths:
        url = f"{root}/{str(path).lstrip('/')}"
        try:
            session.get(url, timeout=timeout, allow_redirects=True)
        except requests.RequestException as exc:
            logger.warning("WMS warmup GET %s failed: %s", url, exc)


def _default_login_page(base_url: str) -> str:
    from urllib.parse import quote

    request_url = quote(f"{base_url.rstrip('/')}/k3/", safe="")
    return f"{base_url.rstrip('/')}/reg/sso/login?requestURL={request_url}"


def fetch_wms_sso_cookie(
    *,
    domain: str,
    auth_config: Any,
    timeout: int = 20,
) -> AuthResult:
    cfg = _parse_auth_config(auth_config)
    try:
        cfg = resolve_auth_config_secrets(cfg)
    except ValueError as exc:
        return AuthResult(error=str(exc))
    username = str(cfg.get("username") or "").strip()
    password = str(cfg.get("password") or "")
    explicit_employee = str(cfg.get("employee_code") or cfg.get("employeecode") or "").strip()
    employee_code = explicit_employee or username
    employee_code_from_default = not bool(explicit_employee)
    if not username or not password:
        return AuthResult(error="WMS SSO 配置缺少 username/password")
    if not employee_code:
        return AuthResult(error="WMS SSO 配置缺少 employee_code（员工标识，登录页第三栏）")

    base = (cfg.get("sso_base_url") or domain or "").strip().rstrip("/")
    if not base:
        return AuthResult(error="WMS SSO 缺少域名或 sso_base_url")
    login_page = str(cfg.get("login_page_url") or _default_login_page(base)).strip()
    max_retries = max(1, min(int(cfg.get("max_captcha_retries") or 10), 15))
    language = str(cfg.get("language") or "CN").strip() or "CN"

    cookie_override = str(cfg.get("cookie_override") or cfg.get("static_cookie") or "").strip()
    if cookie_override:
        logger.info("WMS SSO 使用 auth_config 中的 cookie_override")
        return AuthResult(cookie=cookie_override, extra={"username": username, "source": "override"})

    session = requests.Session()
    apply_no_ssl_verify(session)
    session.headers.update(_browser_session_headers(base))

    try:
        page_resp = session.get(login_page, timeout=timeout)
        if page_resp.status_code >= 400:
            return AuthResult(error=f"打开登录页失败 HTTP {page_resp.status_code}")

        if _needs_second_cert(session, base, username, timeout=timeout):
            return AuthResult(
                error="该账号开启二次认证，暂不支持自动 SSO，请在 auth_config 配置 cookie_override（浏览器复制 Cookie）"
            )

        last_err = ""
        for attempt in range(1, max_retries + 1):
            # 每次重试刷新登录页，避免 requestURL 等隐藏字段过期
            page_resp = session.get(login_page, timeout=timeout)
            if page_resp.status_code >= 400:
                last_err = f"刷新登录页失败 HTTP {page_resp.status_code}"
                continue
            hidden = _extract_hidden_fields(page_resp.text)
            request_url_val = hidden.get("requestURL") or ""
            query_string_val = hidden.get("queryString") or "d41d8cd98f00b204e9800998ecf8427e"

            captcha_url = urljoin(base + "/", f"reg/login/code?t={int(time.time() * 1000)}")
            cap_resp = session.get(
                captcha_url,
                timeout=timeout,
                headers=_browser_session_headers(base, referer=login_page),
            )
            if cap_resp.status_code >= 400 or not cap_resp.content:
                last_err = f"获取验证码失败 HTTP {cap_resp.status_code}"
                continue
            try:
                vericode_candidates = _ocr_captcha_candidates(cap_resp.content)
            except Exception as exc:
                last_err = str(exc)
                continue
            if not vericode_candidates:
                last_err = "验证码 OCR 结果为空"
                continue

            vericode = vericode_candidates[0]
            if os.environ.get("WMS_SSO_DEBUG_CAPTCHA", "").strip().lower() in {"1", "true", "yes"}:
                debug_dir = os.path.join(os.getcwd(), "logs", "wms_captcha")
                os.makedirs(debug_dir, exist_ok=True)
                with open(
                    os.path.join(debug_dir, f"{int(time.time())}_{attempt}_{vericode}.png"),
                    "wb",
                ) as fh:
                    fh.write(cap_resp.content)

            form = {
                "chlanguage": language,
                "requestURL": request_url_val,
                "queryString": query_string_val,
                "moduleCode": hidden.get("moduleCode") or "",
                "theme": hidden.get("theme") or "blue",
                "secondCertPhone": "",
                "macAddress": "",
                "secondCertSmsCode": "",
                "changelanguage": language,
                "username": username,
                "password": _encrypt_password(password),
                "rememberMe": "1",
                "employeecode": employee_code,
                "vericode": vericode,
            }
            submit_url = urljoin(base + "/", "reg/sso/loginSubmit")
            submit_resp = session.post(
                submit_url,
                data=form,
                timeout=timeout,
                allow_redirects=True,
                headers=_browser_session_headers(base, referer=login_page),
            )
            if submit_resp.status_code >= 400:
                last_err = f"登录提交失败 HTTP {submit_resp.status_code}"
                logger.warning("WMS SSO %s", last_err)
                time.sleep(0.15)
                continue

            if is_sso_login_page(submit_resp.text):
                server_err = _extract_login_error(submit_resp.text)
                if server_err and _is_fatal_login_error(server_err):
                    fatal = _format_fatal_login_error(
                        server_err,
                        username=username,
                        employee_code=employee_code,
                        employee_code_from_default=employee_code_from_default,
                    )
                    logger.warning("WMS SSO %s", fatal)
                    return AuthResult(error=fatal)
                hint = f"，服务端提示：{server_err}" if server_err else ""
                last_err = (
                    f"登录未通过(验证码或账号错误) attempt={attempt}, "
                    f"vericode={vericode}{hint}"
                )
                logger.warning("WMS SSO %s", last_err)
                time.sleep(0.15)
                continue

            warmup_paths = cfg.get("warmup_paths")
            _warmup_wms_sessions(
                session,
                base,
                timeout=timeout,
                extra_paths=warmup_paths,
            )

            if _app_session_ready(session):
                cookie = _cookie_header(session)
                logger.info(
                    "WMS SSO 登录成功 attempt=%s user=%s cookie_keys=%s",
                    attempt,
                    username,
                    list(session.cookies.get_dict().keys()),
                )
                return AuthResult(cookie=cookie, extra={"username": username})

            last_err = (
                f"SSO 提交后未获取 IMS 应用会话 attempt={attempt}, "
                f"cookie_keys={list(session.cookies.get_dict().keys())}"
            )
            logger.warning("WMS SSO %s", last_err)

        return AuthResult(error=last_err or "WMS SSO 登录失败")
    except requests.RequestException as exc:
        return AuthResult(error=f"WMS SSO 请求异常: {exc}")
