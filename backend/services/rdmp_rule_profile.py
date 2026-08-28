"""基于 MongoDB 当前 RDMP 规则缓存生成规则画像。"""

from collections import Counter

from models.rdmp_rule_cache import RdmpRuleCache, RdmpRuleCacheState
from services.rule_profile import (
    CATEGORY_LABELS, SCENE_LABELS, analyze_rule, classify_rule, normalize_template,
)


def _rows():
    # 仅使用详情完整拉取成功的快照，避免失败批次造成画像统计缺失。
    states = list(RdmpRuleCacheState.objects(active_batch_id__ne=None, failed_count=0))
    active = {(state.local_project_id, state.active_batch_id): state for state in states if state.active_batch_id}
    rows = []
    for (local_project_id, batch_id), state in active.items():
        for rule in RdmpRuleCache.objects(local_project_id=local_project_id, sync_batch_id=batch_id):
            parsed = rule.parsed_content or {}
            try:
                scene = int(parsed.get('scene') if parsed.get('scene') not in (None, '') else 0)
            except (TypeError, ValueError):
                scene = 0
            try:
                project_id = int(rule.rdmp_project_id)
            except (TypeError, ValueError):
                project_id = 0
            text = rule.query_description or rule.rule_name or parsed.get('query_text') or ''
            category = classify_rule(text, scene)
            rows.append({
                'id': rule.rule_id, 'oid': rule.rule_oid, 'name': text or rule.rule_name,
                'scene': scene, 'scene_label': SCENE_LABELS.get(scene, '其他场景'),
                'status': parsed.get('status', ''), 'project_id': project_id,
                'project_name': '', 'project_code': '', 'version_id': state.version_id,
                'snapshot_id': rule.snapshot_id, 'trace_key': '', 'is_oid_up': 0,
                'created_time': '', 'updated_time': '', 'category': category,
                'category_label': CATEGORY_LABELS[category], 'template': normalize_template(text),
                **analyze_rule(text, scene),
            })
    return rows, states


def _counts(rows, key, label_key):
    result = Counter(row[key] for row in rows)
    labels = {row[key]: row[label_key] for row in rows}
    return [{key: value, 'label': labels.get(value, value), 'count': count} for value, count in result.most_common()]


def load_cached_rule_profile_summary():
    rows, states = _rows()
    if not states:
        return None
    total = len(rows)
    missing = [row for row in rows if row['missing_type'] != 'NOT_MISSING']
    projects = Counter(row['project_id'] for row in rows)
    refreshed = max((state.refreshed_at for state in states if state.refreshed_at), default=None)
    percent = lambda values, denominator: [{**row, 'percent': round(row['count'] * 100 / (denominator or 1), 2)} for row in values]
    return {
        'data_source': 'rdmp_cache', 'source_label': 'RDMP 接口缓存（MongoDB）',
        'selection_note': '统计已刷新项目的当前 RDMP 规则快照；刷新项目规则后画像自动更新。',
        'source_rows': total, 'selected_rows': total, 'project_count': len(projects),
        'project_name_count': 0, 'missing_rule_count': len(missing),
        'last_refreshed_at': refreshed.isoformat() + 'Z' if refreshed else None,
        'scene_counts': percent(_counts(rows, 'scene', 'scene_label'), total),
        'category_counts': percent(_counts(rows, 'category', 'category_label'), total),
        'signal_counts': percent(_counts(rows, 'signal_type', 'signal_label'), total),
        'missing_type_counts': percent(_counts(missing, 'missing_type', 'missing_type_label'), len(missing)),
        'scope_counts': percent(_counts(rows, 'scope_type', 'scope_label'), total),
        'complexity_counts': percent(_counts(rows, 'complexity_level', 'complexity_label'), total),
        'project_counts': percent([{'project_id': key, 'count': count, 'project_name': '', 'project_code': '', 'name_status': 'missing'} for key, count in projects.most_common()], total),
        'status_counts': [],
    }


def list_cached_rule_profile_rules(**filters):
    rows, states = _rows()
    if not states:
        return None
    keyword = filters.get('keyword', '').lower()
    for key in ('category', 'signal_type', 'missing_type', 'complexity_level'):
        value = filters.get(key)
        if value:
            rows = [row for row in rows if row[key] == value]
    if filters.get('scene') is not None:
        rows = [row for row in rows if row['scene'] == filters['scene']]
    if filters.get('project_id') is not None:
        rows = [row for row in rows if row['project_id'] == filters['project_id']]
    if keyword:
        rows = [row for row in rows if keyword in f"{row['oid']} {row['name']} {row['template']}".lower()]
    rows.sort(key=lambda row: (row['project_id'], str(row['id'])))
    page, size = max(1, filters.get('page', 1)), max(1, min(filters.get('size', 20), 200))
    return {'items': rows[(page - 1) * size:page * size], 'total': len(rows), 'page': page, 'size': size}
