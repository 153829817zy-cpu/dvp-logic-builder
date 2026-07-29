import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import BASE_DIR
from utils.time_format import format_beijing_time

CONFIG_FILE = BASE_DIR / 'data' / 'llm_configs.json'
_FILE_LOCK = threading.Lock()


def _mask_key(key: str) -> str:
    if not key:
        return ''
    if len(key) <= 8:
        return '****'
    return key[:4] + '****' + key[-4:]


def _load_all() -> list:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding='utf-8') as f:
            return json.load(f)
    return []


def _save_all(items: list):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def list_llm_configs() -> list[dict]:
    with _FILE_LOCK:
        return [_to_safe(item) for item in _load_all()]


def get_llm_config(config_id: str) -> Optional[dict]:
    with _FILE_LOCK:
        for item in _load_all():
            if item.get('id') == config_id:
                return item
    return None


def get_enabled_llm_config(preferred_id: str = '') -> Optional[dict]:
    with _FILE_LOCK:
        items = _load_all()
        if preferred_id:
            for item in items:
                if item.get('id') == preferred_id and item.get('is_enabled', True):
                    return item
        for item in sorted(items, key=lambda x: x.get('updated_at') or '', reverse=True):
            if item.get('is_enabled', True):
                return item
    return None


def create_llm_config(data: dict) -> dict:
    now = datetime.utcnow().isoformat()
    item = {
        'id': uuid.uuid4().hex[:12],
        'name': (data.get('name') or '默认配置').strip(),
        'api_format': data.get('api_format') or 'openai_chat',
        'api_base': (data.get('api_base') or '').strip(),
        'model_name': (data.get('model_name') or '').strip(),
        'api_key': (data.get('api_key') or '').strip(),
        'is_enabled': bool(data.get('is_enabled', True)),
        'remark': (data.get('remark') or '').strip(),
        'created_at': now,
        'updated_at': now,
    }
    with _FILE_LOCK:
        items = _load_all()
        items.insert(0, item)
        _save_all(items)
    return _to_safe(item)


def update_llm_config(config_id: str, data: dict) -> Optional[dict]:
    with _FILE_LOCK:
        items = _load_all()
        for item in items:
            if item.get('id') != config_id:
                continue
            if 'name' in data:
                item['name'] = (data.get('name') or '').strip()
            if 'api_format' in data:
                item['api_format'] = data.get('api_format') or 'openai_chat'
            if 'api_base' in data:
                item['api_base'] = (data.get('api_base') or '').strip()
            if 'model_name' in data:
                item['model_name'] = (data.get('model_name') or '').strip()
            if data.get('api_key'):
                item['api_key'] = data['api_key'].strip()
            if 'is_enabled' in data:
                item['is_enabled'] = bool(data['is_enabled'])
            if 'remark' in data:
                item['remark'] = (data.get('remark') or '').strip()
            item['updated_at'] = datetime.utcnow().isoformat()
            _save_all(items)
            return _to_safe(item)
    return None


def delete_llm_config(config_id: str) -> bool:
    with _FILE_LOCK:
        items = _load_all()
        new_items = [x for x in items if x.get('id') != config_id]
        if len(new_items) == len(items):
            return False
        _save_all(new_items)
    return True


def _to_safe(item: dict) -> dict:
    return {
        'id': item.get('id'),
        'name': item.get('name'),
        'api_format': item.get('api_format', 'openai_chat'),
        'api_base': item.get('api_base'),
        'model_name': item.get('model_name'),
        'has_api_key': bool(item.get('api_key')),
        'api_key_masked': _mask_key(item.get('api_key', '')),
        'is_enabled': item.get('is_enabled', True),
        'remark': item.get('remark', ''),
        'created_at': format_beijing_time(item.get('created_at')),
        'updated_at': format_beijing_time(item.get('updated_at')),
    }
