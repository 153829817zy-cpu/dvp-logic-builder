import json
from pathlib import Path
from typing import Any, Optional


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _as_list(data: Any) -> list:
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        inner = data.get('data')
        if isinstance(inner, list):
            return inner
        if isinstance(inner, dict):
            for key in ('results', 'list', 'records'):
                if isinstance(inner.get(key), list):
                    return inner[key]
        for key in ('results', 'list', 'records'):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def _pick(obj: dict, *keys, default='') -> Any:
    if not isinstance(obj, dict):
        return default
    for key in keys:
        val = obj.get(key)
        if val is not None and val != '':
            return val
    return default


def _map_visit(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'visitEventId', 'visitId'),
        'name': _pick(row, 'visitEventName', 'visitName', 'name'),
        'oid': _pick(row, 'visitEventOid', 'oid', 'visitOid'),
        'type': _pick(row, 'type', 'visitType'),
        'order': _pick(row, 'orderNum', 'sortNum', 'serialNo'),
    }


def _map_form(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'formId'),
        'oid': _pick(row, 'oid', 'formOid'),
        'name': _pick(row, 'formName', 'name'),
        'repeatability': _pick(row, 'repeatability'),
        'approval_status': _pick(row, 'approvalStatus'),
    }


def _map_group(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'groupId'),
        'oid': _pick(row, 'oid', 'groupOid'),
        'name': _pick(row, 'groupName', 'name'),
        'form_id': _pick(row, '_form_id', 'formId'),
    }


def _map_field(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'fieldId', 'itemId'),
        'oid': _pick(row, 'oid', 'fieldOid'),
        'name': _pick(row, 'fieldName', 'name', 'labelName'),
        'form_name': _pick(row, 'formName'),
        'group_name': _pick(row, 'groupName'),
        'form_id': _pick(row, '_form_id', 'formId'),
        'data_type': _pick(row, 'dataType', 'fieldType'),
        'required': _pick(row, 'requiredStr', 'required'),
        'export_label': _pick(row, 'exportVariableTags', 'exportLabel'),
    }


def _map_version(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'versionId'),
        'code': _pick(row, 'versionCode', 'versionName', 'name'),
        'status': _pick(row, 'status', 'versionStatus'),
        'env_name': _pick(row, 'envName', 'environmentName'),
    }


def _map_snapshot(row: dict) -> dict:
    return {
        'id': _pick(row, 'snapshotId', 'id'),
        'name': _pick(row, 'snapshotName', 'name'),
        'status': _pick(row, 'snapshotStatus', 'status'),
    }


def _map_rule(row: dict) -> dict:
    return {
        'id': _pick(row, 'id', 'ruleId'),
        'oid': _pick(row, 'ruleOid', 'oid'),
        'name': _pick(row, 'ruleName', 'name'),
        'desc': _pick(row, 'ruleDesc', 'description'),
        'scene': _pick(row, 'scene', 'ruleScene'),
        'status': _pick(row, 'status', 'ruleStatus'),
    }


def _map_project_basic(raw: Any) -> dict:
    row = raw if isinstance(raw, dict) else {}
    if isinstance(row.get('data'), dict):
        row = row['data']
    return {
        'id': _pick(row, 'id', 'projectId'),
        'name': _pick(row, 'projectName', 'name'),
        'code': _pick(row, 'projectCode', 'code'),
        'status': _pick(row, 'status', 'projectStatus'),
        'tenant_name': _pick(row, 'tenantName', 'coopTenantName'),
        'service_scope': row.get('serviceScope') or row.get('serviceScopeList') or '',
    }


def load_rdmp_cache_summary(local_path: str) -> dict:
    rdmp_dir = Path(local_path) / 'rdmp'
    if not rdmp_dir.is_dir():
        return {'synced': False, 'message': '尚未同步 RDMP 数据'}

    context = _load_json(rdmp_dir / 'context.json') or {}
    project_raw = _load_json(rdmp_dir / 'project_basic.json')
    version_detail = _load_json(rdmp_dir / 'version_detail.json') or {}
    if isinstance(version_detail, dict) and isinstance(version_detail.get('data'), dict):
        version_detail = version_detail['data']

    versions = [_map_version(v) for v in _as_list(_load_json(rdmp_dir / 'versions.json'))]
    snapshots = [_map_snapshot(s) for s in _as_list(_load_json(rdmp_dir / 'snapshots.json'))]
    visits = [_map_visit(v) for v in _as_list(_load_json(rdmp_dir / 'visits.json'))]
    forms = [_map_form(f) for f in _as_list(_load_json(rdmp_dir / 'forms.json'))]
    groups = [_map_group(g) for g in _as_list(_load_json(rdmp_dir / 'form_groups.json'))]
    fields = [_map_field(f) for f in _as_list(_load_json(rdmp_dir / 'form_items.json'))]
    rules = [_map_rule(r) for r in _as_list(_load_json(rdmp_dir / 'rules.json'))]

    active_version_id = context.get('version_id')
    active_snapshot_id = context.get('snapshot_id')
    active_version = next((v for v in versions if v['id'] == active_version_id), None)
    active_snapshot = next((s for s in snapshots if s['id'] == active_snapshot_id), None)

    form_name_map = {str(f['id']): f['name'] for f in forms if f.get('id')}
    for field in fields:
        if not field.get('form_name') and field.get('form_id'):
            field['form_name'] = form_name_map.get(str(field['form_id']), '')

    # 旧项目可能尚未经历新版同步；读取时即时构建，避免用户必须手动重新初始化。
    from services.project_structure_profile import load_project_structure_profile
    structure_profile = load_project_structure_profile(local_path)

    return {
        'synced': True,
        'context': context,
        'summary': {
            'visit_count': len(visits) or context.get('visit_count', 0),
            'form_count': len(forms) or context.get('form_count', 0),
            'group_count': len(groups),
            'field_count': len(fields),
            'rule_count': len(rules) or context.get('rule_count', 0),
            'version_count': len(versions),
            'snapshot_count': len(snapshots),
        },
        'project': _map_project_basic(project_raw),
        'active_version': active_version or {
            'id': active_version_id,
            'code': _pick(version_detail, 'versionCode', 'versionName'),
            'status': _pick(version_detail, 'status'),
        },
        'active_snapshot': active_snapshot or {
            'id': active_snapshot_id,
            'name': '',
        },
        'version_detail': {
            'code': _pick(version_detail, 'versionCode', 'versionName'),
            'status': _pick(version_detail, 'status'),
            'env_name': _pick(version_detail, 'envName'),
            'desc': _pick(version_detail, 'versionDesc', 'description'),
        },
        'versions': versions,
        'snapshots': snapshots,
        'visits': visits,
        'forms': forms,
        'groups': groups,
        'fields': fields,
        'rules': rules,
        'structure_profile': structure_profile,
    }
