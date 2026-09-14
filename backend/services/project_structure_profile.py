"""从已同步的 RDMP 缓存提取可审计的项目结构画像。

画像只陈述当前项目快照中可观察到的访视、表单、字段组和字段关系；不根据
DVP 文本猜测访视范围或重复作用域。规则生成器可用它确定绑定证据和候选作用域。
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


PROFILE_FILE = 'structure_profile.json'
PROFILE_VERSION = 'rdmp-structure-profile/v1'


def _as_list(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        data = raw.get('data')
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            for key in ('results', 'list', 'records'):
                if isinstance(data.get(key), list):
                    return [item for item in data[key] if isinstance(item, dict)]
        for key in ('results', 'list', 'records'):
            if isinstance(raw.get(key), list):
                return [item for item in raw[key] if isinstance(item, dict)]
    return []


def _pick(row: dict, *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value is not None and value != '':
            return value
    return ''


def _identity(value: Any) -> str:
    return str(value).strip() if value is not None else ''


def _repeatability(row: dict) -> bool | None:
    """返回 True/False；缓存未提供该属性时返回 None，而不是臆测单次。"""
    value = _pick(row, 'repeatability', 'repeatable', 'isRepeat', 'isRepeatable')
    if value == '':
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {'1', 'true', 'yes', 'y', '是'}


def _visit_ids(row: dict) -> set[str]:
    """兼容不同 RDMP 列表接口的访视关联字段。"""
    values: list[Any] = []
    for key in ('visitEventId', 'visitId', 'eventId', 'visitEventIds', 'visitIds', 'eventIds'):
        value = row.get(key)
        if value not in (None, ''):
            values.append(value)
    ids: set[str] = set()
    for value in values:
        if isinstance(value, (list, tuple, set)):
            ids.update(_identity(item) for item in value if _identity(item))
        else:
            ids.update(part.strip() for part in str(value).replace(';', ',').split(',') if part.strip())
    return ids


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    with path.open(encoding='utf-8') as handle:
        return json.load(handle)


def build_structure_profile(
    visits: Any,
    forms: Any,
    groups: Any,
    fields: Any,
    *,
    context: dict | None = None,
) -> dict:
    """构造纯数据画像，便于单元测试和不同同步入口复用。"""
    visit_rows = _as_list(visits)
    form_rows = _as_list(forms)
    group_rows = _as_list(groups)
    field_rows = _as_list(fields)

    visit_index: dict[str, dict] = {}
    for row in visit_rows:
        visit_id = _identity(_pick(row, 'id', 'visitEventId', 'visitId'))
        if not visit_id:
            continue
        visit_index[visit_id] = {
            'id': visit_id,
            'oid': _identity(_pick(row, 'visitEventOid', 'oid', 'visitOid')),
            'name': str(_pick(row, 'visitEventName', 'visitName', 'name') or ''),
            'type': str(_pick(row, 'type', 'visitType') or ''),
            'order': _pick(row, 'orderNum', 'sortNum', 'serialNo'),
        }

    groups_by_form: dict[str, list[dict]] = defaultdict(list)
    for row in group_rows:
        form_id = _identity(_pick(row, '_form_id', 'formId'))
        if form_id:
            groups_by_form[form_id].append(row)

    fields_by_form: dict[str, list[dict]] = defaultdict(list)
    for row in field_rows:
        form_id = _identity(_pick(row, '_form_id', 'formId'))
        if form_id:
            fields_by_form[form_id].append(row)

    form_profiles: list[dict] = []
    matrix: list[dict] = []
    for row in form_rows:
        form_id = _identity(_pick(row, 'id', 'formId'))
        if not form_id:
            continue
        linked_visits = sorted(_visit_ids(row))
        group_rows_for_form = groups_by_form.get(form_id, [])
        form_repeatable = _repeatability(row)
        repeatable_groups = [group for group in group_rows_for_form if _repeatability(group) is True]
        group_repeatability_known = any(_repeatability(group) is not None for group in group_rows_for_form)
        profile = {
            'id': form_id,
            'oid': _identity(_pick(row, 'oid', 'formOid')),
            'name': str(_pick(row, 'formName', 'name') or ''),
            'repeatable': form_repeatable,
            'repeatability_known': form_repeatable is not None,
            'visit_ids': linked_visits,
            'visit_names': [visit_index[vid]['name'] for vid in linked_visits if vid in visit_index],
            'group_count': len(group_rows_for_form),
            'field_count': len(fields_by_form.get(form_id, [])),
            'repeatable_group_count': len(repeatable_groups),
            'group_repeatability_known': group_repeatability_known,
            'has_repeatable_node': form_repeatable is True or bool(repeatable_groups),
        }
        form_profiles.append(profile)
        for visit_id in linked_visits:
            matrix.append({
                'visit_id': visit_id,
                'visit_oid': visit_index.get(visit_id, {}).get('oid', ''),
                'visit_name': visit_index.get(visit_id, {}).get('name', ''),
                'form_id': form_id,
                'form_oid': profile['oid'],
                'form_name': profile['name'],
                'has_repeatable_node': profile['has_repeatable_node'],
            })

    visit_profiles = []
    matrix_count_by_visit = Counter(item['visit_id'] for item in matrix)
    for visit in visit_index.values():
        visit_profiles.append({**visit, 'form_count': matrix_count_by_visit[visit['id']]})

    return {
        'version': PROFILE_VERSION,
        'context': {
            key: (context or {}).get(key)
            for key in ('project_id', 'version_id', 'snapshot_id')
        },
        'summary': {
            'visit_count': len(visit_profiles),
            'form_count': len(form_profiles),
            'matrix_relation_count': len(matrix),
            'forms_with_repeatable_nodes': sum(1 for form in form_profiles if form['has_repeatable_node']),
            'forms_without_cached_visit_relation': sum(1 for form in form_profiles if not form['visit_ids']),
        },
        'visits': sorted(visit_profiles, key=lambda item: (str(item.get('order') or ''), item['name'])),
        'forms': sorted(form_profiles, key=lambda item: item['name']),
        'visit_form_matrix': matrix,
    }


def build_project_structure_profile(local_path: str) -> dict:
    """从项目目录下 ``rdmp/`` 缓存构建画像；缺失缓存按空列表处理。"""
    rdmp_dir = Path(local_path) / 'rdmp'
    context = _load_json(rdmp_dir / 'context.json') or {}
    return build_structure_profile(
        _load_json(rdmp_dir / 'visits.json'),
        _load_json(rdmp_dir / 'forms.json'),
        _load_json(rdmp_dir / 'form_groups.json'),
        _load_json(rdmp_dir / 'form_items.json'),
        context=context if isinstance(context, dict) else {},
    )


def write_project_structure_profile(local_path: str) -> dict:
    """写入项目缓存，供规则解析、诊断和界面复用。"""
    profile = build_project_structure_profile(local_path)
    path = Path(local_path) / 'rdmp' / PROFILE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
    return profile


def load_project_structure_profile(local_path: str) -> dict:
    """优先读取缓存画像；旧项目没有画像时按现有 RDMP 缓存即时构建。"""
    path = Path(local_path) / 'rdmp' / PROFILE_FILE
    raw = _load_json(path)
    if isinstance(raw, dict) and raw.get('version') == PROFILE_VERSION:
        return raw
    return build_project_structure_profile(local_path)
