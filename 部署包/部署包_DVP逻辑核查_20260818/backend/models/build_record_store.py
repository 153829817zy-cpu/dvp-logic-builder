"""构建历史存储 — MongoDB 不可用时自动降级到 JSON 文件。"""
import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import BASE_DIR

STORE_FILE = BASE_DIR / 'data' / 'build_records.json'
_FILE_LOCK = threading.Lock()


def _load_all() -> list[dict]:
    if STORE_FILE.exists():
        with open(STORE_FILE, encoding='utf-8') as f:
            return json.load(f)
    return []


def _save_all(items: list[dict]):
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE_FILE, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def create_build_record(
    filename: str,
    total_rows: int,
    type_stats: dict,
    rules: list[dict],
) -> dict:
    """创建构建记录（JSON 文件存储），返回完整记录。"""
    now = datetime.utcnow().isoformat()
    record = {
        'id': uuid.uuid4().hex[:12],
        'filename': filename,
        'total_rows': total_rows,
        'type_stats': type_stats,
        'rules': rules,
        'created_at': now,
    }
    with _FILE_LOCK:
        items = _load_all()
        items.insert(0, record)
        _save_all(items)
    return record


def list_build_records(limit: int = 20) -> list[dict]:
    """列出最近的构建记录（摘要，不含 rules 详情）。"""
    with _FILE_LOCK:
        items = _load_all()
    result = []
    for r in items[:limit]:
        result.append({
            'id': r['id'],
            'filename': r['filename'],
            'total_rows': r['total_rows'],
            'type_stats': r['type_stats'],
            'rule_count': len(r.get('rules', [])),
            'created_at': r['created_at'],
        })
    return result


def get_build_record(record_id: str) -> Optional[dict]:
    """获取单条构建记录详情（含 rules）。"""
    with _FILE_LOCK:
        items = _load_all()
    for r in items:
        if r['id'] == record_id:
            return r
    return None


def delete_build_record(record_id: str) -> bool:
    """删除构建记录，返回是否成功。"""
    with _FILE_LOCK:
        items = _load_all()
        new_items = [r for r in items if r['id'] != record_id]
        if len(new_items) == len(items):
            return False
        _save_all(new_items)
    return True
