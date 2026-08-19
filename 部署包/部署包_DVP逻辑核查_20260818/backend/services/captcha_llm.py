import re

from services.llm_invoke import invoke_llm_chat

_CAPTCHA_SYSTEM = (
    '你是验证码识别助手。用户会提供一张验证码图片（data URL）。'
    '只输出图片中的验证码字符本身：不要空格、不要标点、不要解释、不要 Markdown。'
    '若包含字母请按图中大小写输出；若无法辨认则只输出一个问号 ?'
)


def recognize_captcha_text(captcha_data_url: str, *, llm_config: dict) -> str:
    image_url = (captcha_data_url or '').strip()
    if not image_url:
        raise ValueError('验证码图片为空')
    if not llm_config:
        raise ValueError('未配置可用的大模型')

    messages = [
        {'role': 'system', 'content': _CAPTCHA_SYSTEM},
        {
            'role': 'user',
            'content': [
                {'type': 'text', 'text': '请识别验证码：'},
                {'type': 'image_url', 'image_url': {'url': image_url}},
            ],
        },
    ]
    result = invoke_llm_chat(llm_config, messages, max_tokens=32, timeout=60)
    if not result.get('success'):
        raise ValueError(result.get('error') or '大模型识别验证码失败')

    raw = (result.get('message') or '').strip()
    raw = re.sub(r'^```[a-z]*\n?', '', raw, flags=re.I)
    raw = re.sub(r'\n?```$', '', raw)
    return raw.strip()
