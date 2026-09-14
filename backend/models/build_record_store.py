"""构建历史存储 — MongoDB 不可用时自动降级到 JSON 文件。"""
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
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
    project_id: str | None = None,
    required_metrics: dict | None = None,
) -> dict:
    """创建构建记录（JSON 文件存储），返回完整记录。"""
    now = datetime.utcnow().isoformat()
    record = {
        'id': uuid.uuid4().hex[:12],
        'project_id': project_id or '',
        'filename': filename,
        'total_rows': total_rows,
        'type_stats': type_stats,
        'required_metrics': required_metrics or {},
        'rules': rules,
        'created_at': now,
    }
    with _FILE_LOCK:
        items = _load_all()
        items.insert(0, record)
        _save_all(items)
    return record


def list_build_records(limit: int = 20, project_id: str | None = None) -> list[dict]:
    """列出最近的构建记录（摘要，不含 rules 详情）。"""
    with _FILE_LOCK:
        items = _load_all()
    result = []
    if project_id:
        items = [r for r in items if r.get('project_id') == project_id]
    for r in items[:limit]:
        result.append({
            'id': r['id'],
            'project_id': r.get('project_id', ''),
            'filename': r['filename'],
            'total_rows': r['total_rows'],
            'type_stats': r['type_stats'],
            'required_metrics': r.get('required_metrics', {}),
            'rule_count': len(r.get('rules', [])),
            'created_at': r['created_at'],
        })
    return result


def build_metrics_by_project(project_ids: list[str]) -> dict[str, dict]:
    """汇总每个项目累计及本周构建的规则数。"""
    metrics = {project_id: {'total_rules': 0, 'week_rules': 0} for project_id in project_ids}
    if not metrics:
        return metrics

    now = datetime.now(timezone(timedelta(hours=8)))
    week_start = (now - timedelta(days=now.weekday())).date()
    with _FILE_LOCK:
        items = _load_all()
    for record in items:
        project_id = record.get('project_id') or ''
        if project_id not in metrics:
            continue
        rule_count = len(record.get('rules', []))
        metrics[project_id]['total_rules'] += rule_count
        try:
            created_at = datetime.fromisoformat(record.get('created_at', ''))
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            if created_at.astimezone(now.tzinfo).date() >= week_start:
                metrics[project_id]['week_rules'] += rule_count
        except (TypeError, ValueError):
            continue
    return metrics


def get_build_record(record_id: str) -> Optional[dict]:
    """获取单条构建记录详情（含 rules）。"""
    with _FILE_LOCK:
        items = _load_all()
    for r in items:
        if r['id'] == record_id:
            return r
    return None


def delete_build_record(record_id: str, project_id: str | None = None) -> bool:
    """删除构建记录，返回是否成功。"""
    with _FILE_LOCK:
        items = _load_all()
        new_items = [r for r in items if not (
            r['id'] == record_id and (project_id is None or r.get('project_id') == project_id)
        )]
        if len(new_items) == len(items):
            return False
        _save_all(new_items)
    return True
