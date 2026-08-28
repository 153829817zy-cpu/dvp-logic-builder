"""RDMP 账号密码登录（验证码 + 大模型识别）。"""

import re
import time
import uuid as _uuid
from typing import Any, Iterator, Optional
from urllib.parse import urljoin

import requests

from services.rdmp_password_crypto import encrypt_password_for_login

# 手动验证码会话缓存：{session_key: (Session, timestamp)}
_manual_sessions: dict[str, tuple["requests.Session", float]] = {}
_MANUAL_SESSION_TTL = 300  # 5 分钟过期

CAPTCHA_PATH = "/api/system/login/getCaptcha"
LOGIN_PATHS = {
    'phone': '/api/system/login/phonePasswordLogin',
    'email': '/api/system/login/emailPasswordLogin',
    'username': '/api/system/login/userPasswordLogin',
}
REQUEST_TIMEOUT = 30
MAX_CAPTCHA_ATTEMPTS = 3

DEFAULT_HEADERS = {
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Time-Zone': 'Asia/Shanghai',
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36'
    ),
    'lang': 'zh',
    'systemFlag': '1',
}

CAPTCHA_ERROR_CODES = {10001, 10002}
_CAPTCHA_MSG_KEYWORDS = ('验证码', '校验码', 'captcha', 'verify code', 'verifycode')


class RdmpLoginError(Exception):
    pass


def detect_login_type(username: str) -> str:
    name = (username or '').strip()
    if re.fullmatch(r'1\d{10}', name):
        return 'phone'
    if '@' in name:
        return 'email'
    return 'username'


def _normalize_base_url(api_base_url: str) -> str:
    url = (api_base_url or '').strip().rstrip('/')
    if not url:
        raise RdmpLoginError('未配置 RDMP API 地址')
    if not url.startswith('http'):
        url = f'https://{url}'
    return url


def _as_str(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and value == int(value):
            return str(int(value))
        return str(value)
    return str(value).strip()


def _build_session_headers(base_url: str, *, token: str = '') -> dict:
    headers = dict(DEFAULT_HEADERS)
    base = base_url.rstrip('/')
    headers['Referer'] = f'{base}/'
    headers['Origin'] = base
    if token:
        headers['token'] = _as_str(token)
    return headers


def _is_captcha_login_error(code: Any, message: str) -> bool:
    if code in CAPTCHA_ERROR_CODES:
        return True
    msg = (message or '').strip().lower()
    for kw in _CAPTCHA_MSG_KEYWORDS:
        if kw.isascii():
            if kw.lower() in msg:
                return True
        elif kw in (message or ''):
            return True
    return False


def _extract_token(body: dict) -> str:
    if not body.get('success') and body.get('code') not in (0, None):
        msg = (body.get('message') or '登录失败').strip()
        raise RdmpLoginError(msg)
    data = body.get('data')
    if isinstance(data, str) and data.strip():
        return data.strip()
    if isinstance(data, dict):
        for key in ('token', 'accessToken', 'access_token'):
            val = data.get(key)
            if val and str(val).strip():
                return str(val).strip()
    raise RdmpLoginError('登录成功但响应中未找到 token')


def _sanitize_captcha_code(raw: Any) -> str:
    text = _as_str(raw)
    text = re.sub(r'\s+', '', text)
    return re.sub(r'[^0-9A-Za-z\-]', '', text)


def _response_json_or_error(resp: requests.Response, action: str) -> dict:
    """将 RDMP 网关的 HTML/空响应转换为面向用户的登录错误。"""
    status = getattr(resp, 'status_code', None)
    if status is not None and status >= 400:
        raise RdmpLoginError(f'{action}失败：RDMP 返回 HTTP {status}')
    try:
        body = resp.json()
    except (ValueError, requests.RequestException) as exc:
        content_type = (getattr(resp, 'headers', {}).get('Content-Type') or '未知类型').split(';', 1)[0]
        raise RdmpLoginError(
            f'{action}失败：RDMP 返回非 JSON 响应（HTTP {status or "未知"}，{content_type}）。'
            '请检查 RDMP 地址、网络或网关状态。'
        ) from exc
    if not isinstance(body, dict):
        raise RdmpLoginError(f'{action}失败：RDMP JSON 响应格式无效')
    return body


def fetch_captcha(*, base_url: str, session: Optional[requests.Session] = None) -> tuple[str, str]:
    sess = session or requests.Session()
    url = urljoin(base_url + '/', CAPTCHA_PATH.lstrip('/'))
    try:
        resp = sess.get(url, headers=_build_session_headers(base_url), timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        raise RdmpLoginError(f'获取验证码失败：网络请求异常: {exc}') from exc
    body = _response_json_or_error(resp, '获取验证码')
    if not body.get('success') and body.get('code') not in (0, None):
        raise RdmpLoginError(body.get('message') or '获取验证码失败')
    data = body.get('data') or {}
    uid = _as_str(data.get('uid'))
    captcha_image = _as_str(data.get('captcha'))
    if not uid or not captcha_image:
        raise RdmpLoginError('验证码响应缺少 uid 或图片')
    return uid, captcha_image


def _build_login_payload(login_type: str, username: str, encrypted_password: str, uid: str, captcha: str) -> dict:
    payload = {
        'password': encrypted_password,
        'captcha': captcha,
        'uid': uid,
    }
    if login_type == 'phone':
        payload['phone'] = username
    elif login_type == 'email':
        payload['email'] = username
    else:
        payload['username'] = username
    return payload


def _login_progress_event(step: str, message: str, **extra: Any) -> dict:
    return {'step': step, 'message': message, **extra}


def iter_rdmp_login(
    *,
    base_url: str,
    username: str,
    password: str,
    llm_config: dict,
) -> Iterator[dict]:
    user_name = (username or '').strip()
    pwd = (password or '').strip()
    if not user_name:
        raise RdmpLoginError('用户名不能为空')
    if not pwd:
        raise RdmpLoginError('密码不能为空')
    if not llm_config:
        raise RdmpLoginError('未配置可用的大模型，请先在大模型设置中添加并启用')

    base = _normalize_base_url(base_url)
    login_type = detect_login_type(user_name)
    login_path = LOGIN_PATHS[login_type]
    login_url = urljoin(base + '/', login_path.lstrip('/'))
    sess = requests.Session()
    last_err = '登录失败'

    yield _login_progress_event('prepare', f'登录方式：{login_type}')

    for attempt in range(1, MAX_CAPTCHA_ATTEMPTS + 1):
        uid, captcha_image = fetch_captcha(base_url=base, session=sess)

        yield _login_progress_event(
            'captcha',
            f'第 {attempt}/{MAX_CAPTCHA_ATTEMPTS} 次：已获取验证码，正在识别…',
            attempt=attempt,
            captcha_image=captcha_image,
        )
        from services.captcha_llm import recognize_captcha_text
        captcha_code = _sanitize_captcha_code(
            recognize_captcha_text(captcha_image, llm_config=llm_config)
        )
        if not captcha_code:
            last_err = '大模型未能识别验证码'
            yield _login_progress_event(
                'captcha_retry',
                f'第 {attempt}/{MAX_CAPTCHA_ATTEMPTS} 次：{last_err}，将重试',
                attempt=attempt,
                captcha_image=captcha_image,
            )
            continue

        yield _login_progress_event(
            'captcha',
            f'第 {attempt}/{MAX_CAPTCHA_ATTEMPTS} 次：识别为「{captcha_code}」，正在登录…',
            attempt=attempt,
            captcha_image=captcha_image,
            captcha_code=captcha_code,
        )

        encrypted_password = encrypt_password_for_login(user_name, pwd)
        payload = _build_login_payload(login_type, user_name, encrypted_password, uid, captcha_code)
        headers = _build_session_headers(base)
        headers['Content-Type'] = 'application/json;charset=UTF-8'

        yield _login_progress_event(
            'login',
            f'第 {attempt}/{MAX_CAPTCHA_ATTEMPTS} 次：正在提交登录…',
            attempt=attempt,
            captcha_image=captcha_image,
            captcha_code=captcha_code,
        )
        try:
            resp = sess.post(login_url, headers=headers, json=payload, timeout=REQUEST_TIMEOUT)
            body = _response_json_or_error(resp, '登录')
        except requests.RequestException as exc:
            raise RdmpLoginError(f'登录请求失败: {exc}') from exc

        if not isinstance(body, dict):
            raise RdmpLoginError('登录响应格式无效')

        code = body.get('code')
        message = (body.get('message') or '').strip()
        if body.get('success') or code in (0, None):
            try:
                token = _extract_token(body)
            except RdmpLoginError as exc:
                last_err = str(exc)
                yield _login_progress_event('login_retry', last_err, attempt=attempt)
                continue
            yield _login_progress_event('login_success', '登录成功，已获取 Token', token=token, attempt=attempt)
            return

        if _is_captcha_login_error(code, message):
            last_err = message or '验证码错误'
            yield _login_progress_event('captcha_retry', last_err, attempt=attempt)
            continue

        raise RdmpLoginError(message or last_err)

    raise RdmpLoginError(last_err)


def _cleanup_manual_sessions():
    """清理过期的手动验证码会话。"""
    now = time.time()
    expired = [k for k, (_, ts) in _manual_sessions.items() if now - ts > _MANUAL_SESSION_TTL]
    for k in expired:
        _manual_sessions.pop(k, None)


def fetch_captcha_for_manual(base_url: str) -> dict:
    """获取验证码图片，保留 session 供后续手动登录使用。"""
    base = _normalize_base_url(base_url)
    sess = requests.Session()
    uid, captcha_image = fetch_captcha(base_url=base, session=sess)
    session_key = _uuid.uuid4().hex
    _manual_sessions[session_key] = (sess, time.time())
    _cleanup_manual_sessions()
    return {
        'session_key': session_key,
        'uid': uid,
        'captcha_image': captcha_image,
    }


def manual_login_with_captcha(
    *,
    base_url: str,
    session_key: str,
    username: str,
    password: str,
    uid: str,
    captcha: str,
) -> str:
    """使用用户手动输入的验证码登录，返回 token。"""
    base = _normalize_base_url(base_url)
    sess = _manual_sessions.pop(session_key, None)
    if sess is not None:
        sess = sess[0]
    if sess is None:
        raise RdmpLoginError('验证码会话已过期，请重新获取验证码')

    user_name = (username or '').strip()
    pwd = (password or '').strip()
    if not user_name:
        raise RdmpLoginError('用户名不能为空')
    if not pwd:
        raise RdmpLoginError('密码不能为空')

    captcha_code = _sanitize_captcha_code(captcha)
    if not captcha_code:
        raise RdmpLoginError('验证码不能为空')

    login_type = detect_login_type(user_name)
    login_path = LOGIN_PATHS[login_type]
    login_url = urljoin(base + '/', login_path.lstrip('/'))

    encrypted_password = encrypt_password_for_login(user_name, pwd)
    payload = _build_login_payload(login_type, user_name, encrypted_password, uid, captcha_code)
    headers = _build_session_headers(base)
    headers['Content-Type'] = 'application/json;charset=UTF-8'

    try:
        resp = sess.post(login_url, headers=headers, json=payload, timeout=REQUEST_TIMEOUT)
        body = _response_json_or_error(resp, '登录')
    except requests.RequestException as exc:
        raise RdmpLoginError(f'登录请求失败: {exc}') from exc

    if not isinstance(body, dict):
        raise RdmpLoginError('登录响应格式无效')

    code = body.get('code')
    message = (body.get('message') or '').strip()

    if body.get('success') or code in (0, None):
        return _extract_token(body)

    if _is_captcha_login_error(code, message):
        raise RdmpLoginError(message or '验证码错误，请重新获取验证码并输入')

    raise RdmpLoginError(message or '登录失败')
