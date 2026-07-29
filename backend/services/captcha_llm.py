import re

from services.llm_invoke import invoke_llm_chat

_CAPTCHA_SYSTEM = (
    '你是登录验证码识别助手。用户会提供一张验证码图片（data URL）。'
    '验证码可能是：'
    '1) 普通字符/数字验证码；'
    '2) 算术题验证码（如 3+9=?、7-2=?、4×3=?），此时必须计算出最终答案并只输出结果数字。'
    '只输出应填入登录框的最终答案：不要空格、不要标点、不要公式、不要解释、不要 Markdown。'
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
                {'type': 'text', 'text': '请识别验证码；若是算式请直接给出计算结果：'},
                {'type': 'image_url', 'image_url': {'url': image_url}},
            ],
        },
    ]
    # 视觉识别偶发较慢，超时放宽到 120s
    result = invoke_llm_chat(llm_config, messages, max_tokens=64, timeout=120)
    if not result.get('success'):
        raise ValueError(result.get('error') or '大模型识别验证码失败')

    raw = (result.get('message') or '').strip()
    raw = re.sub(r'^```[a-z]*\n?', '', raw, flags=re.I)
    raw = re.sub(r'\n?```$', '', raw)
    return raw.strip()