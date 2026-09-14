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
PROFILE_VERSION = 'rdmp-structure-profile/v2'


def _as_list(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        data = raw.get('data')
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            # RDMP 访视接口把列表放在 ``data.visitListRespList``，而其他
            # 列表接口通常使用 results/list/records。画像必须兼容两者，不能
            # 因为读不到访视矩阵而把多访视表误判为“通用表单”。
            for key in ('visitListRespList', 'results', 'list', 'records'):
                if isinstance(data.get(key), list):
                    return [item for item in data[key] if isinstance(item, dict)]
        for key in ('visitListRespList', 'results', 'list', 'records'):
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
    for key in (
        'visitEventId', 'visitId', 'eventId', 'visitEventIds', 'visitIds', 'eventIds',
        # forms.json 使用 applyEvent（如 "V0,V2,V3"）保存访视矩阵关系。
        'applyEvent', 'applyEvents',
    ):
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


def _split_ids(value: Any) -> set[str]:
    if isinstance(value, (list, tuple, set)):
        return {_identity(item) for item in value if _identity(item)}
    return {
        part.strip()
        for part in str(value or '').replace(';', ',').split(',')
        if part.strip()
    }


def _group_form_ids(row: dict, form_id_by_oid: dict[str, str]) -> set[str]:
    """解析字段组所属表单，优先可信的原始关联字段。

    历史同步缓存会为同一字段组写入多份 ``_form_id`` 副本；该字段反映抓取
    上下文，不一定是字段组真实所属表单。RDMP 的 formIds/applyForm 才是原始
    关联，因此不能让错误的副本把所有表单标记为可重复。
    """
    explicit_ids = _split_ids(row.get('formIds')) or _split_ids(row.get('formId'))
    if explicit_ids:
        return explicit_ids
    form_oids = _split_ids(row.get('applyForm'))
    resolved_by_oid = {form_id_by_oid[oid] for oid in form_oids if oid in form_id_by_oid}
    if resolved_by_oid:
        return resolved_by_oid
    return _split_ids(row.get('_form_id'))


def _unique_group_rows(rows: list[dict]) -> list[dict]:
    """同步缓存可能按访问上下文重复字段组；画像只保留一次结构证据。"""
    unique: dict[tuple[str, str, str, str], dict] = {}
    for row in rows:
        key = (
            _identity(_pick(row, 'id', 'groupId')),
            _identity(_pick(row, 'oid', 'groupOid')),
            str(_pick(row, 'formGroupName', 'groupName', 'name') or ''),
            str(_pick(row, 'repeatability', 'repeatable', 'isRepeat', 'isRepeatable') or ''),
        )
        unique.setdefault(key, row)
    return list(unique.values())


def _form_scope_type(*, linked_visits: list[str], has_repeatable_node: bool) -> str:
    """只依据当前快照的结构给表单分型，不从中文表单名猜测业务含义。"""
    if has_repeatable_node:
        return 'LOG_REPEATABLE'
    if len(linked_visits) > 1:
        return 'NORMAL_MULTI_VISIT'
    if len(linked_visits) == 1:
        return 'NORMAL_SINGLE_VISIT'
    return 'COMMON_UNASSIGNED'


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
    visit_aliases: dict[str, str] = {}
    for row in visit_rows:
        visit_id = _identity(_pick(row, 'id', 'visitEventId', 'visitId'))
        if not visit_id:
            continue
        visit = {
            'id': visit_id,
            'oid': _identity(_pick(row, 'visitEventOid', 'oid', 'visitOid')),
            'name': str(_pick(row, 'visitEventName', 'visitName', 'cnName', 'name') or ''),
            'type': str(_pick(row, 'type', 'visitType') or ''),
            'order': _pick(row, 'orderNum', 'sortNum', 'serialNo'),
        }
        visit_index[visit_id] = visit
        for alias in (
            visit_id,
            visit['oid'],
            _identity(_pick(row, 'code', 'visitCode', 'visitEventCode')),
        ):
            if alias:
                visit_aliases[alias] = visit_id

    form_id_by_oid = {
        _identity(_pick(row, 'oid', 'formOid')): _identity(_pick(row, 'id', 'formId'))
        for row in form_rows
        if _identity(_pick(row, 'oid', 'formOid')) and _identity(_pick(row, 'id', 'formId'))
    }

    groups_by_form: dict[str, list[dict]] = defaultdict(list)
    for row in group_rows:
        for form_id in _group_form_ids(row, form_id_by_oid):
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
        # form 记录可能引用访视主键，也可能引用 V0/V1 这类 code；统一转换
        # 成当前缓存中的 visit id，未解析到的引用不伪装成已确认关系。
        linked_visits = sorted({
            visit_aliases[reference]
            for reference in _visit_ids(row)
            if reference in visit_aliases
        })
        group_rows_for_form = _unique_group_rows(groups_by_form.get(form_id, []))
        form_repeatable = _repeatability(row)
        repeatable_groups = [group for group in group_rows_for_form if _repeatability(group) is True]
        group_repeatability_known = any(_repeatability(group) is not None for group in group_rows_for_form)
        has_repeatable_node = form_repeatable is True or bool(repeatable_groups)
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
            'has_repeatable_node': has_repeatable_node,
            # 可重复字段组是 Log 语义的唯一结构证据；表单名含“记录”或“Log”
            # 不能作为判断条件。字段组名称保留给诊断与人工确认。
            'repeatable_group_names': sorted({
                str(_pick(group, 'formGroupName', 'groupName', 'name') or '')
                for group in repeatable_groups
                if str(_pick(group, 'formGroupName', 'groupName', 'name') or '')
            }),
            'scope_type': _form_scope_type(
                linked_visits=linked_visits,
                has_repeatable_node=has_repeatable_node,
            ),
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
            'normal_single_visit_forms': sum(1 for form in form_profiles if form['scope_type'] == 'NORMAL_SINGLE_VISIT'),
            'normal_multi_visit_forms': sum(1 for form in form_profiles if form['scope_type'] == 'NORMAL_MULTI_VISIT'),
            'repeatable_log_forms': sum(1 for form in form_profiles if form['scope_type'] == 'LOG_REPEATABLE'),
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
