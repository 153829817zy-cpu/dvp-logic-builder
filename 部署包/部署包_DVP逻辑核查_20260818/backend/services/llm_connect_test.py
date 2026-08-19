"""大模型连通性检测：OpenAI 兼容 Chat Completions、Anthropic Messages"""

from typing import Any
from urllib.parse import urlparse, urlunparse

import requests

API_FORMAT_OPENAI_CHAT = 'openai_chat'
API_FORMAT_ANTHROPIC_MESSAGES = 'anthropic_messages'

VALID_API_FORMATS = frozenset({API_FORMAT_OPENAI_CHAT, API_FORMAT_ANTHROPIC_MESSAGES})

DEFAULT_ANTHROPIC_VERSION = '2023-06-01'


def resolve_api_format(api_base: str, fmt: str) -> str:
    f = (fmt or API_FORMAT_OPENAI_CHAT).strip()
    if f not in VALID_API_FORMATS:
        f = API_FORMAT_OPENAI_CHAT
    try:
        netloc = urlparse((api_base or '').strip()).netloc.lower()
        host = netloc.split('@')[-1].split(':')[0]
    except Exception:
        host = ''
    if host.endswith('anthropic.com') and f == API_FORMAT_OPENAI_CHAT:
        return API_FORMAT_ANTHROPIC_MESSAGES
    return f


def _netloc_host(netloc: str) -> str:
    return (netloc or '').split('@')[-1].split(':')[0].lower()


def _is_ppio_openai_api_host(host: str) -> bool:
    return host in ('api.ppinfra.com', 'api.ppio.com')


def normalize_openai_base(url: str) -> str:
    u = (url or '').strip().rstrip('/')
    low = u.lower()
    suffix = '/chat/completions'
    if low.endswith(suffix):
        u = u[: -len(suffix)].rstrip('/')
        low = u.lower()

    parsed = urlparse(u)
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        path = (parsed.path or '').strip('/')
        if not path:
            u = urlunparse((parsed.scheme, parsed.netloc, '/v1', '', '', '')).rstrip('/')
        elif _is_ppio_openai_api_host(_netloc_host(parsed.netloc)) and path == 'openai':
            u = urlunparse((parsed.scheme, parsed.netloc, '/openai/v1', '', '', '')).rstrip('/')
    return u


def normalize_anthropic_base(url: str) -> str:
    u = (url or '').strip().rstrip('/')
    low = u.lower()
    if low.endswith('/messages'):
        u = u[: -len('/messages')].rstrip('/')

    parsed = urlparse(u)
    if parsed.scheme in ('http', 'https') and parsed.netloc:
        path = (parsed.path or '').strip('/')
        if not path:
            u = urlunparse((parsed.scheme, parsed.netloc, '/v1', '', '', '')).rstrip('/')
    return u


def _parse_json_response(r: requests.Response) -> tuple[dict, dict[str, Any]]:
    extra: dict[str, Any] = {'http_status': r.status_code}
    try:
        body = r.json() if r.content else {}
        if not isinstance(body, dict):
            body = {}
        if isinstance(body.get('error'), dict):
            extra['error_message'] = body['error'].get('message')
    except ValueError:
        body = {}
    return body, extra


def _fail_http(
    r: requests.Response, body: dict, extra: dict[str, Any], api_kind: str
) -> tuple[bool, str, dict[str, Any]]:
    if isinstance(body, dict):
        err = body.get('error')
        if isinstance(err, dict) and err.get('message'):
            return False, f"接口返回错误: {err.get('message')}", extra
        if isinstance(err, str):
            return False, f'接口返回错误: {err}', extra
        if body.get('message') and api_kind != 'anthropic':
            return False, f"接口返回错误: {body.get('message')}", extra
    text = (r.text or '')[:800]
    msg = f'请求失败 (HTTP {r.status_code}): {text or "无响应体"}'
    if r.status_code == 404:
        if api_kind == 'anthropic':
            msg += (
                '。Anthropic Messages 的基础地址一般为 https://api.anthropic.com/v1 ，'
                '实际请求为 …/v1/messages；请勿把 /messages 填进基础地址。'
            )
        else:
            msg += (
                '。多为「API 基础地址」路径不对：OpenAI 兼容接口常见为 …/v1/chat/completions，'
                '例如 https://api.openai.com/v1 或火山 https://ark.cn-beijing.volces.com/api/v3。'
            )
    return False, msg, extra


def test_openai_compatible_chat(
    api_base: str, model_name: str, api_key: str, timeout: int = 25
) -> tuple[bool, str, dict[str, Any]]:
    base = normalize_openai_base(api_base)
    if not base:
        return False, '请填写 API 基础地址', {}
    if not base.startswith(('http://', 'https://')):
        return False, 'API 地址需以 http:// 或 https:// 开头', {}
    if not (model_name or '').strip():
        return False, '请填写模型名称', {}
    if not (api_key or '').strip():
        return False, '请填写 API Key', {}

    url = f'{base}/chat/completions'
    payload = {
        'model': (model_name or '').strip(),
        'messages': [{'role': 'user', 'content': 'ping'}],
        'max_tokens': 8,
    }
    try:
        r = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {(api_key or "").strip()}',
                'Content-Type': 'application/json',
            },
            json=payload,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return False, f'网络错误: {exc}', {}

    body, extra = _parse_json_response(r)

    if r.status_code == 200 and isinstance(body, dict) and 'choices' in body:
        return True, '连通成功，已收到模型响应', {'usage': body.get('usage'), **extra}

    if r.status_code == 200:
        return False, '连通异常：响应中无 choices 字段', extra

    return _fail_http(r, body, extra, 'openai')


def test_anthropic_messages(
    api_base: str, model_name: str, api_key: str, timeout: int = 25
) -> tuple[bool, str, dict[str, Any]]:
    base = normalize_anthropic_base(api_base)
    if not base:
        return False, '请填写 API 基础地址', {}
    if not base.startswith(('http://', 'https://')):
        return False, 'API 地址需以 http:// 或 https:// 开头', {}
    if not (model_name or '').strip():
        return False, '请填写模型名称', {}
    if not (api_key or '').strip():
        return False, '请填写 API Key', {}

    url = f'{base}/messages'
    payload = {
        'model': (model_name or '').strip(),
        'max_tokens': 64,
        'messages': [{'role': 'user', 'content': 'ping'}],
    }
    try:
        r = requests.post(
            url,
            headers={
                'x-api-key': (api_key or '').strip(),
                'anthropic-version': DEFAULT_ANTHROPIC_VERSION,
                'Content-Type': 'application/json',
            },
            json=payload,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        return False, f'网络错误: {exc}', {}

    body, extra = _parse_json_response(r)

    if r.status_code == 200 and isinstance(body, dict):
        if body.get('type') == 'message' or 'content' in body:
            usage = body.get('usage') if isinstance(body.get('usage'), dict) else {}
            return True, '连通成功，已收到 Anthropic 响应', {'usage': usage, **extra}

    if r.status_code == 200:
        return False, '连通异常：响应格式非 Anthropic Messages', extra

    return _fail_http(r, body, extra, 'anthropic')


def _format_label_zh(fmt: str) -> str:
    if fmt == API_FORMAT_ANTHROPIC_MESSAGES:
        return 'Anthropic Messages'
    return 'OpenAI 兼容（Chat Completions）'


def test_llm_connection(
    api_format: str,
    api_base: str,
    model_name: str,
    api_key: str,
    timeout: int = 25,
) -> tuple[bool, str, dict[str, Any]]:
    fmt0 = resolve_api_format(api_base, api_format)
    if fmt0 not in VALID_API_FORMATS:
        return False, f'不支持的 API 格式: {fmt0}', {}

    other = (
        API_FORMAT_OPENAI_CHAT
        if fmt0 == API_FORMAT_ANTHROPIC_MESSAGES
        else API_FORMAT_ANTHROPIC_MESSAGES
    )
    order = [fmt0, other]
    last_fail: tuple[bool, str, dict[str, Any]] = (False, '', {})

    for i, fmt in enumerate(order):
        if fmt == API_FORMAT_ANTHROPIC_MESSAGES:
            ok, msg, extra = test_anthropic_messages(api_base, model_name, api_key, timeout=timeout)
        else:
            ok, msg, extra = test_openai_compatible_chat(api_base, model_name, api_key, timeout=timeout)

        if ok:
            detail = dict(extra or {})
            detail['api_format_used'] = fmt
            if fmt != fmt0:
                msg = (
                    f'{msg}（当前网关实际为「{_format_label_zh(fmt)}」，'
                    f'请在配置中将「API 格式」改为该项。）'
                )
            return True, msg, detail

        last_fail = (ok, msg, extra)
        http_status = (extra or {}).get('http_status')
        if http_status is None or http_status != 404:
            return False, msg, extra
        if i == len(order) - 1:
            break

    _ok, last_msg, last_extra = last_fail
    combined = (
        f'{last_msg} 已依次尝试「{_format_label_zh(order[0])}」与「{_format_label_zh(order[1])}」，'
        '仍返回 404。请核对网关文档中的路径。'
    )
    return False, combined, {**(last_extra or {}), 'tried_both_formats': True}
