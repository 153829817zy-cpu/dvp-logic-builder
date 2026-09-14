"""RDMP 推送记录存储。

推送结果包含逐条失败原因；不能只留在浏览器内存中，否则重启后无法定位失败规则。
使用 JSON 存储以兼容 MongoDB 不可用的本地部署模式。
"""
import json
import threading
import uuid
from datetime import datetime, timezone

from config import BASE_DIR

STORE_FILE = BASE_DIR / 'data' / 'push_records.json'
_FILE_LOCK = threading.Lock()


def _load_all() -> list[dict]:
    if not STORE_FILE.exists():
        return []
    with open(STORE_FILE, encoding='utf-8') as file:
        return json.load(file)


def _save_all(items: list[dict]) -> None:
    STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STORE_FILE, 'w', encoding='utf-8') as file:
        json.dump(items, file, ensure_ascii=False, indent=2)


def create_push_record(
    *,
    filename: str,
    local_project_id: str | None,
    dry_run: bool,
    summary: dict,
    results: list[dict],
) -> dict:
    record = {
        'id': uuid.uuid4().hex[:12],
        'filename': filename,
        'local_project_id': local_project_id or '',
        'dry_run': dry_run,
        'summary': summary,
        'results': results,
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    with _FILE_LOCK:
        items = _load_all()
        items.insert(0, record)
        _save_all(items[:100])
    return record


def list_push_records(local_project_id: str | None = None, limit: int = 20) -> list[dict]:
    with _FILE_LOCK:
        items = _load_all()
    if local_project_id:
        items = [item for item in items if item.get('local_project_id') == local_project_id]
    return [{
        'id': item['id'],
        'local_project_id': item.get('local_project_id', ''),
        'filename': item.get('filename', ''),
        'dry_run': item.get('dry_run', False),
        'summary': item.get('summary', {}),
        'created_at': item.get('created_at', ''),
    } for item in items[:limit]]


def get_push_record(record_id: str) -> dict | None:
    with _FILE_LOCK:
        for item in _load_all():
            if item.get('id') == record_id:
                return item
    return None


def delete_push_record(record_id: str, *, local_project_id: str | None = None) -> bool:
    """删除指定项目下的一条本地推送/试运行记录。"""
    with _FILE_LOCK:
        items = _load_all()
        for index, item in enumerate(items):
            if item.get('id') != record_id:
                continue
            if local_project_id and item.get('local_project_id') != local_project_id:
                return False
            del items[index]
            _save_all(items)
            return True
    return False
