"""问题上报 / 反馈 的本地 JSON 存储。

与 services/project_store.py 保持一致：以 BASE_DIR/data/feedback.json 作为索引文件，
附件保存在 BASE_DIR/data/feedback_attachments/。使用线程锁保证并发安全，不依赖 MongoDB，
在无数据库环境下也能正常工作（便于后期迭代）。
"""
import json
import threading
import uuid
from datetime import datetime
from pathlib import Path

from config import BASE_DIR
from utils.time_format import format_beijing_time

FEEDBACK_FILE = BASE_DIR / 'data' / 'feedback.json'
ATTACH_DIR = BASE_DIR / 'data' / 'feedback_attachments'
_FILE_LOCK = threading.Lock()

FEEDBACK_TYPES = ['bug', 'feature', 'question', 'other']
FEEDBACK_SEVERITIES = ['low', 'medium', 'high', 'critical']
FEEDBACK_STATUSES = ['new', 'acknowledged', 'in_progress', 'resolved', 'closed', 'rejected']


# ----------------------------- 底层读写 -----------------------------
def _load() -> list:
    if FEEDBACK_FILE.exists():
        try:
            with open(FEEDBACK_FILE, encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _save(items: list):
    FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FEEDBACK_FILE, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def _now() -> str:
    return datetime.utcnow().isoformat()


def _sanitize_for_api(item: dict) -> dict:
    data = dict(item)
    for key in ('created_at', 'updated_at', 'resolved_at'):
        if data.get(key):
            data[key] = format_beijing_time(data[key])
    return data


# ----------------------------- 对外接口 -----------------------------
def list_feedback(*, type: str = None, status: str = None, keyword: str = None,
                  page: int = 1, size: int = 20) -> dict:
    with _FILE_LOCK:
        items = _load()

    kw = (keyword or '').strip().lower()
    filtered = []
    for it in items:
        if type and it.get('type') != type:
            continue
        if status and it.get('status') != status:
            continue
        if kw:
            hay = ' '.join(str(it.get(k, '')) for k in
                           ('title', 'description', 'steps', 'contact', 'source_page', 'resolution'))
            if kw not in hay.lower():
                continue
        filtered.append(it)

    # 统计各状态数量
    stats = {s: 0 for s in FEEDBACK_STATUSES}
    for it in items:
        s = it.get('status', 'new')
        if s in stats:
            stats[s] += 1

    total = len(filtered)
    page = max(1, int(page or 1))
    size = max(1, min(100, int(size or 20)))
    start = (page - 1) * size
    page_items = filtered[start:start + size]
    # 列表也格式化时间
    page_items = [_sanitize_for_api(it) for it in page_items]

    return {
        'items': page_items,
        'total': total,
        'page': page,
        'size': size,
        'stats': stats,
    }


def get_feedback(feedback_id: str) -> dict | None:
    with _FILE_LOCK:
        for it in _load():
            if it.get('id') == feedback_id:
                return _sanitize_for_api(it)
    return None


def create_feedback(*, feedback_id: str = None, title: str, description: str, type: str = 'bug',
                    severity: str = 'medium', steps: str = '', environment: str = '',
                    contact: str = '', source_page: str = '', attachments: list = None) -> dict:
    type = type if type in FEEDBACK_TYPES else 'other'
    severity = severity if severity in FEEDBACK_SEVERITIES else 'medium'
    feedback_id = feedback_id or uuid.uuid4().hex[:12]
    now = _now()
    record = {
        'id': feedback_id,
        'title': (title or '').strip(),
        'type': type,
        'severity': severity,
        'description': (description or '').strip(),
        'steps': (steps or '').strip(),
        'environment': (environment or '').strip(),
        'contact': (contact or '').strip(),
        'source_page': (source_page or '').strip(),
        'attachments': attachments or [],
        'status': 'new',
        'assignee': '',
        'resolution': '',
        'created_at': now,
        'updated_at': now,
        'resolved_at': '',
    }
    with _FILE_LOCK:
        items = _load()
        items.insert(0, record)
        _save(items)
    return _sanitize_for_api(record)


def update_feedback(feedback_id: str, **fields) -> dict | None:
    allowed = {'status', 'assignee', 'resolution', 'severity', 'type'}
    with _FILE_LOCK:
        items = _load()
        target = next((it for it in items if it.get('id') == feedback_id), None)
        if not target:
            return None
        for k, v in fields.items():
            if k in allowed and v is not None:
                target[k] = v
        # 状态流转：进入终态时记录 resolved_at
        new_status = target.get('status')
        if new_status in ('resolved', 'closed') and not target.get('resolved_at'):
            target['resolved_at'] = _now()
        if new_status in ('new', 'acknowledged', 'in_progress'):
            target['resolved_at'] = ''
        target['updated_at'] = _now()
        _save(items)
        return _sanitize_for_api(target)


def delete_feedback(feedback_id: str) -> bool:
    with _FILE_LOCK:
        items = _load()
        target = next((it for it in items if it.get('id') == feedback_id), None)
        if not target:
            return False
        # 清理附件
        for att in target.get('attachments', []):
            fn = att.get('filename')
            if fn:
                try:
                    (ATTACH_DIR / fn).unlink(missing_ok=True)
                except OSError:
                    pass
        _save([it for it in items if it.get('id') != feedback_id])
    return True


def save_attachment_file(feedback_id: str, original_filename: str, data: bytes) -> dict:
    """保存附件到 feedback_attachments 目录，返回 {filename, url, size}。"""
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    ext = ''
    if '.' in original_filename:
        ext = original_filename.rsplit('.', 1)[1].lower()[:10]
        ext = ''.join(ch for ch in ext if ch.isalnum())
        ext = '.' + ext if ext else ''
    # 取出不含扩展名的基名，避免最终文件名出现 .png.png 这样的重复扩展名
    base_only = original_filename
    if '.' in base_only:
        base_only = base_only.rsplit('.', 1)[0]
    safe_base = ''.join(ch for ch in base_only if ch.isalnum() or ch in '._-')[:40]
    stored = f'{feedback_id}_{uuid.uuid4().hex[:6]}_{safe_base}{ext}'
    (ATTACH_DIR / stored).write_bytes(data)
    return {
        'filename': stored,
        'url': f'/api/feedback/attachments/{stored}',
        'size': len(data),
    }
