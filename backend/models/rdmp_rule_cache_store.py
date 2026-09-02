from datetime import datetime
from uuid import uuid4

from mongoengine import Q

from models.rdmp_rule_cache import RdmpRuleCache, RdmpRuleCacheState


def _iso(value):
    return value.replace(microsecond=0).isoformat() + 'Z' if value else None


def _serialize_state(state):
    if not state:
        return None
    return {
        'project_id': state.local_project_id,
        'rdmp_project_id': state.rdmp_project_id,
        'version_id': state.version_id,
        'snapshot_id': state.snapshot_id,
        'rule_count': state.rule_count or 0,
        'detail_count': state.detail_count or 0,
        'failed_count': state.failed_count or 0,
        'refreshed_at': _iso(state.refreshed_at),
        'last_error': state.last_error or '',
    }


def save_rule_refresh(local_project_id, rdmp_project_id, version_id, snapshot_id, rows, errors, *, project_name='', project_code=''):
    """将列表行和详情逐条写入 MongoDB，并将本批次设为当前可见快照。"""
    batch_id = uuid4().hex
    now = datetime.utcnow()
    for row in rows:
        parsed = row.get('parsed_content') or {}
        target_field = parsed.get('target_field') or {}
        target_form = parsed.get('target_form') or {}
        target_visit = parsed.get('target_visit') or {}
        RdmpRuleCache.objects(
            local_project_id=str(local_project_id), sync_batch_id=batch_id, rule_id=str(row['rule_id']),
        ).modify(
            upsert=True,
            new=True,
            set__rdmp_project_id=str(rdmp_project_id),
            set__snapshot_id=str(snapshot_id),
            set__rule_oid=str(row.get('rule_oid') or ''),
            set__rule_name=str(row.get('rule_name') or ''),
            set__query_description=str(parsed.get('query_text') or ''),
            set__target_path=str((parsed.get('target') or {}).get('path') or ''),
            set__target_field_name=str(target_field.get('name') or ''),
            set__target_field_oid=str(target_field.get('oid') or ''),
            set__target_field_uid=str(target_field.get('uid') or ''),
            set__target_form_name=str(target_form.get('name') or ''),
            set__target_visit_name=str(target_visit.get('name') or ''),
            set__condition_expression=str(parsed.get('condition_expression') or ''),
            set__result_expression=str(parsed.get('result_expression') or ''),
            set__writing_pattern=str(parsed.get('writing_pattern') or ''),
            set__list_data=row.get('list_data') or {},
            set__detail_data=row.get('detail_data') or {},
            set__parsed_content=row.get('parsed_content') or {},
            set__refreshed_at=now,
        )

    # 仅在完整拉取成功时清理旧快照；失败批次仍保留，便于问题定位。
    if not errors:
        RdmpRuleCache.objects(local_project_id=str(local_project_id), sync_batch_id__ne=batch_id).delete()

    state = RdmpRuleCacheState.objects(local_project_id=str(local_project_id)).modify(
        upsert=True,
        new=True,
        set__rdmp_project_id=str(rdmp_project_id),
        set__project_name=str(project_name or ''),
        set__project_code=str(project_code or ''),
        set__version_id=str(version_id),
        set__snapshot_id=str(snapshot_id),
        set__active_batch_id=batch_id,
        set__rule_count=len(rows) + len(errors),
        set__detail_count=len(rows),
        set__failed_count=len(errors),
        set__refreshed_at=now,
        set__last_error=(errors[0].get('error') if errors else ''),
        set_on_insert__local_project_id=str(local_project_id),
    )
    return _serialize_state(state)


def get_rule_refresh_state(local_project_id):
    return _serialize_state(RdmpRuleCacheState.objects(local_project_id=str(local_project_id)).first())


def list_cached_rules(local_project_id, page=1, size=50, keyword=''):
    state_doc = RdmpRuleCacheState.objects(local_project_id=str(local_project_id)).first()
    if not state_doc or not state_doc.active_batch_id:
        return {'state': _serialize_state(state_doc), 'items': [], 'total': 0}
    query = RdmpRuleCache.objects(
        local_project_id=str(local_project_id), sync_batch_id=state_doc.active_batch_id,
    )
    if keyword:
        query = query.filter(Q(rule_oid__icontains=keyword) | Q(rule_name__icontains=keyword))
    total = query.count()
    rows = query.order_by('rule_oid').skip((page - 1) * size).limit(size)
    return {
        'state': _serialize_state(state_doc),
        'items': [_serialize_rule(row, include_detail=False) for row in rows],
        'total': total,
    }


def get_cached_rule_detail(local_project_id, rule_id):
    state = RdmpRuleCacheState.objects(local_project_id=str(local_project_id)).first()
    if not state or not state.active_batch_id:
        return None
    row = RdmpRuleCache.objects(
        local_project_id=str(local_project_id), sync_batch_id=state.active_batch_id, rule_id=str(rule_id),
    ).first()
    return _serialize_rule(row, include_detail=True) if row else None


def _serialize_rule(row, include_detail):
    data = {
        'rule_id': row.rule_id,
        'oid': row.rule_oid,
        'name': row.rule_name,
        'query_description': row.query_description,
        'target_path': row.target_path,
        'target_field_name': row.target_field_name,
        'target_field_oid': row.target_field_oid,
        'target_field_uid': row.target_field_uid,
        'target_form_name': row.target_form_name,
        'target_visit_name': row.target_visit_name,
        'condition_expression': row.condition_expression,
        'result_expression': row.result_expression,
        'writing_pattern': row.writing_pattern,
        'refreshed_at': _iso(row.refreshed_at),
        'list_data': row.list_data or {},
        'parsed_content': row.parsed_content or {},
    }
    if include_detail:
        data['detail_data'] = row.detail_data or {}
    return data
