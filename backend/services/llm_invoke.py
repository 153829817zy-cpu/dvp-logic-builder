import time
import threading
from typing import Any

import requests

from services.llm_connect_test import (
    API_FORMAT_ANTHROPIC_MESSAGES,
    API_FORMAT_OPENAI_CHAT,
    DEFAULT_ANTHROPIC_VERSION,
    normalize_anthropic_base,
    normalize_openai_base,
    resolve_api_format,
    test_llm_connection,
)


# AI 补充是可选增强，不能因为 DNS/网络暂时故障反复阻塞 DVP 解析。仅对请求层
# 网络异常熔断；HTTP 业务错误仍照常返回，便于用户修正模型配置后立即重试。
_NETWORK_COOLDOWN_SECONDS = 60
_network_circuit_lock = threading.Lock()
_network_unavailable_until = 0.0
_network_unavailable_reason = ''


def _network_circuit_error() -> str:
    with _network_circuit_lock:
        remaining = _network_unavailable_until - time.monotonic()
        reason = _network_unavailable_reason
    if remaining <= 0:
        return ''
    return f'模型服务暂时不可达，将在 {max(1, int(remaining))} 秒后自动重试' + (f'：{reason}' if reason else '')


def _record_network_failure(error: str) -> None:
    global _network_unavailable_until, _network_unavailable_reason
    with _network_circuit_lock:
        _network_unavailable_until = time.monotonic() + _NETWORK_COOLDOWN_SECONDS
        # 网络库错误可能很长；页面提示保留可操作摘要，不回显请求配置或载荷。
        _network_unavailable_reason = str(error or '网络连接失败')[:180]


def _clear_network_failure() -> None:
    global _network_unavailable_until, _network_unavailable_reason
    with _network_circuit_lock:
        _network_unavailable_until = 0.0
        _network_unavailable_reason = ''


def _upstream_error_message(
    fmt: str,
    status_code: int,
    err_dict: dict[str, Any],
    body: dict[str, Any],
    r: requests.Response,
) -> str:
    err = err_dict if isinstance(err_dict, dict) else {}
    em = err.get('message') or body.get('message') or (r.text or '')[:500]
    em = (em or '').strip()
    if not em:
        em = f'HTTP {status_code}'
    if status_code == 404:
        if fmt == API_FORMAT_ANTHROPIC_MESSAGES:
            em += (
                '。Anthropic Messages 的基础地址一般为 https://api.anthropic.com/v1 ，'
                '实际请求为 …/v1/messages。'
            )
        else:
            em += (
                '。多为「API 基础地址」路径不对：OpenAI 兼容接口常见为 …/v1/chat/completions，'
                '火山引擎为 https://ark.cn-beijing.volces.com/api/v3。'
            )
    return em


def _split_system_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    system_parts: list[str] = []
    rest: list[dict] = []
    for m in messages:
        role = (m.get('role') or '').strip()
        c = m.get('content')
        if isinstance(c, list):
            text = ''
            for block in c:
                if isinstance(block, dict) and block.get('type') == 'text':
                    text += str(block.get('text') or '')
            c = text
        elif not isinstance(c, str):
            c = str(c) if c is not None else ''
        if role == 'system':
            if c:
                system_parts.append(c)
        elif role == 'tool':
            rest.append({'role': 'user', 'content': f'[tool]\n{c}'})
        elif role in ('user', 'assistant'):
            rest.append({'role': role, 'content': c})
        else:
            rest.append({'role': 'user', 'content': c})
    return '\n\n'.join(system_parts).strip(), rest


def _extract_openai_text(body: dict[str, Any]) -> str:
    ch = body.get('choices') or []
    if not ch:
        return ''
    msg = ch[0].get('message') or {}
    c = msg.get('content')
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for block in c:
            if isinstance(block, dict) and block.get('type') == 'text':
                parts.append(str(block.get('text') or ''))
        return ''.join(parts)
    return ''


def _extract_anthropic_text(body: dict[str, Any]) -> str:
    parts = body.get('content') or []
    out: list[str] = []
    for p in parts:
        if isinstance(p, dict) and p.get('type') == 'text':
            out.append(str(p.get('text') or ''))
    return ''.join(out)


def invoke_llm_chat(
    config: dict,
    messages: list[dict],
    *,
    max_tokens: int = 256,
    timeout: int = 60,
) -> dict[str, Any]:
    t0 = time.time()
    api_base = config.get('api_base') or ''
    api_key = (config.get('api_key') or '').strip()
    model_name = (config.get('model_name') or '').strip()
    fmt = resolve_api_format(api_base, config.get('api_format') or API_FORMAT_OPENAI_CHAT)

    if not api_base or not api_key or not model_name:
        return {'success': False, 'message': '', 'error': '大模型配置不完整'}

    circuit_error = _network_circuit_error()
    if circuit_error:
        return {
            'success': False,
            'message': '',
            'error': circuit_error,
            'duration_ms': int((time.time() - t0) * 1000),
        }

    max_tokens = max(16, min(int(max_tokens or 256), 8192))

    try:
        if fmt == API_FORMAT_ANTHROPIC_MESSAGES:
            base = normalize_anthropic_base(api_base)
            url = f'{base}/messages'
            system, msgs = _split_system_messages(messages)
            if not msgs:
                return {
                    'success': False,
                    'message': '',
                    'error': 'messages 不能为空',
                    'duration_ms': int((time.time() - t0) * 1000),
                }
            payload: dict[str, Any] = {
                'model': model_name,
                'max_tokens': max_tokens,
                'messages': msgs,
            }
            if system:
                payload['system'] = system
            resp = requests.post(
                url,
                headers={
                    'x-api-key': api_key,
                    'anthropic-version': DEFAULT_ANTHROPIC_VERSION,
                    'Content-Type': 'application/json',
                },
                json=payload,
                timeout=timeout,
            )
        else:
            base = normalize_openai_base(api_base)
            url = f'{base}/chat/completions'
            payload = {
                'model': model_name,
                'messages': messages,
                'max_tokens': max_tokens,
                'temperature': 0,
            }
            resp = requests.post(
                url,
                headers={
                    'Authorization': f'Bearer {api_key}',
                    'Content-Type': 'application/json',
                },
                json=payload,
                timeout=timeout,
            )
    except requests.RequestException as exc:
        _record_network_failure(str(exc))
        return {
            'success': False,
            'message': '',
            'error': f'网络错误: {exc}',
            'duration_ms': int((time.time() - t0) * 1000),
        }

    duration_ms = int((time.time() - t0) * 1000)
    _clear_network_failure()
    try:
        body = resp.json() if resp.content else {}
        if not isinstance(body, dict):
            body = {}
    except ValueError:
        body = {}

    if fmt == API_FORMAT_ANTHROPIC_MESSAGES:
        if resp.status_code == 200 and isinstance(body, dict):
            if body.get('type') == 'message' or 'content' in body:
                return {
                    'success': True,
                    'message': _extract_anthropic_text(body).strip(),
                    'usage': body.get('usage'),
                    'error': '',
                    'duration_ms': duration_ms,
                }
        err = body.get('error') if isinstance(body.get('error'), dict) else {}
        return {
            'success': False,
            'message': '',
            'error': _upstream_error_message(API_FORMAT_ANTHROPIC_MESSAGES, resp.status_code, err, body, resp),
            'duration_ms': duration_ms,
        }

    if resp.status_code == 200 and isinstance(body, dict) and 'choices' in body:
        return {
            'success': True,
            'message': _extract_openai_text(body).strip(),
            'usage': body.get('usage'),
            'error': '',
            'duration_ms': duration_ms,
        }

    err = body.get('error') if isinstance(body.get('error'), dict) else {}
    return {
        'success': False,
        'message': '',
        'error': _upstream_error_message(API_FORMAT_OPENAI_CHAT, resp.status_code, err, body, resp),
        'duration_ms': duration_ms,
    }


def test_llm_connect(config: dict) -> dict:
    ok, msg, extra = test_llm_connection(
        config.get('api_format') or API_FORMAT_OPENAI_CHAT,
        config.get('api_base') or '',
        config.get('model_name') or '',
        config.get('api_key') or '',
        timeout=30,
    )
    if ok:
        return {'success': True, 'message': msg, **extra}
    return {'success': False, 'message': msg, **extra}
