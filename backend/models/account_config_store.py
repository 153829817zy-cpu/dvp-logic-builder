import json
import os
import threading
from datetime import datetime
from pathlib import Path

from config import BASE_DIR, RDMP_API_BASE
from utils.time_format import format_beijing_time

CONFIG_FILE = BASE_DIR / 'data' / 'account_config.json'
_FILE_LOCK = threading.Lock()

DEFAULT_CONFIG = {
    'rdmp_base_url': RDMP_API_BASE,
    'username': '',
    'password': '',
    'token': '',
    'token_fetched_at': None,
    'captcha_llm_config_id': '',
}


def _mask_key(key: str) -> str:
    if not key:
        return ''
    if len(key) <= 8:
        return '****'
    return key[:4] + '****' + key[-4:]


def _load_account_config_unlocked() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding='utf-8') as f:
            data = json.load(f)
            return {**DEFAULT_CONFIG, **data}
    return dict(DEFAULT_CONFIG)


def load_account_config() -> dict:
    with _FILE_LOCK:
        return _load_account_config_unlocked()


def save_account_config(data: dict) -> dict:
    with _FILE_LOCK:
        current = _load_account_config_unlocked()
        for key in ('rdmp_base_url', 'username', 'captcha_llm_config_id'):
            if key in data:
                current[key] = (data.get(key) or '').strip()
        if data.get('password'):
            current['password'] = data['password']
        if data.get('token'):
            current['token'] = data['token'].strip()
            current['token_fetched_at'] = datetime.utcnow().isoformat()
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(current, f, ensure_ascii=False, indent=2)
        return to_safe_dict(current)


def update_token(token: str):
    with _FILE_LOCK:
        current = _load_account_config_unlocked()
        current['token'] = token.strip()
        current['token_fetched_at'] = datetime.utcnow().isoformat()
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(current, f, ensure_ascii=False, indent=2)


def get_effective_rdmp_token() -> str:
    token = (load_account_config().get('token') or '').strip()
    if token:
        return token
    return (os.getenv('RDMP_TOKEN') or '').strip()


def get_effective_rdmp_base_url() -> str:
    url = (load_account_config().get('rdmp_base_url') or '').strip()
    return url or RDMP_API_BASE


def to_safe_dict(data: dict) -> dict:
    return {
        'rdmp_base_url': data.get('rdmp_base_url') or RDMP_API_BASE,
        'username': data.get('username') or '',
        'has_password': bool(data.get('password')),
        'has_token': bool(data.get('token')),
        'token_masked': _mask_key(data.get('token', '')),
        'token_fetched_at': format_beijing_time(data.get('token_fetched_at')),
        'captcha_llm_config_id': data.get('captcha_llm_config_id') or '',
    }
