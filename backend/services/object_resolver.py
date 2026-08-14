import copy
from typing import Optional

from services.rdmp_client import RdmpClient


STRUCT_TYPE_MAP = {
    1: 'EVENT_GROUP',
    2: 'EVENT',
    3: 'FORM',
    4: 'ITEM_GROUP',
    6: 'ITEM',
}

LAB_DATA_TYPES = {
    'checkresult': 'checkResult',
    'normalrange': 'normalRange',
    'clinicaljudgment': 'clinicalJudgment',
}


class ObjectResolveError(Exception):
    pass


def build_visit_map(client: RdmpClient, *, project_id: int, version_id: int, snapshot_id: int) -> dict[str, int]:
    """访视中文名 -> visitEventId"""
    mapping: dict[str, int] = {}
    try:
        resp = client.list_visits(project_id=project_id, version_id=version_id, snapshot_id=snapshot_id)
    except Exception:
        return mapping
    for visit in _flatten_visits(resp):
        name = (visit.get('cnName') or visit.get('visitEventName') or '').strip()
        vid = visit.get('id') or visit.get('visitEventId')
        if not name or vid is None:
            continue
        try:
            mapping[name] = int(vid)
        except (TypeError, ValueError):
            continue
    return mapping


def resolve_visit_event_id(
    visit_name: str,
    *,
    visit_map: Optional[dict[str, int]] = None,
) -> Optional[int]:
    visit_name = (visit_name or '').strip()
    if not visit_name or not visit_map:
        return None
    if visit_name in visit_map:
        return visit_map[visit_name]
    for name, vid in visit_map.items():
        if visit_name in name or name in visit_name:
            return vid
    return None


def resolve_field(
    client: RdmpClient,
    *,
    snapshot_id: int,
    version_id: int,
    field_label: str,
    form_name: str = '',
    visit_name: str = '',
    visit_event_id: Optional[int] = None,
    project_id: Optional[int] = None,
    visit_map: Optional[dict[str, int]] = None,
    data_type: str = '',
    item_group_oid: Optional[str] = None,
) -> dict:
    field_label = (field_label or '').strip()
    if not field_label:
        raise ObjectResolveError('字段标签为空')

    if visit_event_id is None:
        if visit_map is None and project_id is not None:
            visit_map = build_visit_map(
                client,
                project_id=project_id,
                version_id=version_id,
                snapshot_id=snapshot_id,
            )
        visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)

    candidates = _collect_field_candidates(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        field_label=field_label,
        form_name=form_name,
        visit_name=visit_name,
        visit_event_id=visit_event_id,
        data_type=data_type,
        item_group_oid=item_group_oid,
    )

    if not candidates:
        parts = [f'未找到字段「{field_label}」']
        if form_name:
            parts.append(f'（表单：{form_name}）')
        if visit_name:
            parts.append(f'（访视：{visit_name}）')
        if visit_event_id is None and visit_name:
            parts.append('；访视未匹配，请检查 DVP 中的访视名称与 RDMP 是否一致')
        raise ObjectResolveError(''.join(parts))

    candidates.sort(key=lambda x: x[0], reverse=True)
    return build_selector_element(client, candidates[0][1])


def resolve_field_by_data_type(
    client: RdmpClient,
    *,
    snapshot_id: int,
    version_id: int,
    data_type: str,
    field_label: str = '',
    form_name: str = '',
    visit_name: str = '',
    visit_event_id: Optional[int] = None,
    project_id: Optional[int] = None,
    visit_map: Optional[dict[str, int]] = None,
    item_group_oid: Optional[str] = None,
) -> dict:
    data_type = (data_type or '').strip()
    if not data_type:
        raise ObjectResolveError('实验室字段 dataType 为空')

    if visit_event_id is None:
        if visit_map is None and project_id is not None:
            visit_map = build_visit_map(
                client,
                project_id=project_id,
                version_id=version_id,
                snapshot_id=snapshot_id,
            )
        visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)

    candidates = _collect_field_candidates(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        field_label=field_label or data_type,
        form_name=form_name,
        visit_name=visit_name,
        visit_event_id=visit_event_id,
        data_type=data_type,
        item_group_oid=item_group_oid,
    )

    if not candidates:
        label_hint = f'「{field_label}」' if field_label else f'dataType={data_type}'
        parts = [f'未找到实验室字段{label_hint}']
        if form_name:
            parts.append(f'（表单：{form_name}）')
        if visit_name:
            parts.append(f'（访视：{visit_name}）')
        raise ObjectResolveError(''.join(parts))

    candidates.sort(key=lambda x: x[0], reverse=True)
    return build_selector_element(client, candidates[0][1])


def resolve_lab_fields(
    client: RdmpClient,
    *,
    snapshot_id: int,
    version_id: int,
    result_field_label: str,
    range_field_label: str,
    condition_field_label: str = '',
    form_name: str = '',
    visit_name: str = '',
    project_id: Optional[int] = None,
    visit_map: Optional[dict[str, int]] = None,
) -> dict[str, dict]:
    """在同一检测项 IG 下解析实验室相关字段。"""
    result = resolve_field(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        field_label=result_field_label,
        form_name=form_name,
        visit_name=visit_name,
        project_id=project_id,
        visit_map=visit_map,
        data_type='checkResult',
    )
    item_group_oid = _extract_item_group_oid(result)

    range_field = resolve_field_by_data_type(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        data_type='normalRange',
        field_label=range_field_label,
        form_name=form_name,
        visit_name=visit_name,
        project_id=project_id,
        visit_map=visit_map,
        item_group_oid=item_group_oid,
    )

    fields = {
        'result': result,
        'range': range_field,
    }

    if condition_field_label:
        fields['condition'] = resolve_field_by_data_type(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            data_type='clinicalJudgment',
            field_label=condition_field_label,
            form_name=form_name,
            visit_name=visit_name,
            project_id=project_id,
            visit_map=visit_map,
            item_group_oid=item_group_oid,
        )

    return fields


def _collect_field_candidates(
    client: RdmpClient,
    *,
    snapshot_id: int,
    version_id: int,
    field_label: str,
    form_name: str,
    visit_name: str,
    visit_event_id: Optional[int],
    data_type: str = '',
    item_group_oid: Optional[str] = None,
) -> list[tuple[int, dict]]:
    candidates: list[tuple[int, dict]] = []
    seen_ids: set[str] = set()

    def add_items(items: list[dict]):
        for item in items:
            item_id = str(item.get('id') or item.get('oid') or id(item))
            score = _score_item(
                item,
                field_label,
                form_name,
                visit_name,
                data_type=data_type,
                item_group_oid=item_group_oid,
            )
            if score <= 0 or item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            candidates.append((score, item))

    for keyword in _search_keywords(field_label, form_name):
        resp = client.search_objects(
            snapshot_id=snapshot_id,
            version_id=version_id,
            content=keyword,
            node_type=RdmpClient.ITEM_NODE_TYPE,
            visit_event_id=visit_event_id,
        )
        add_items(client.flatten_items(resp))

    # RDMP 对中文关键词搜索常返回空；在指定访视下拉全量字段再本地匹配
    if not candidates and visit_event_id:
        resp = client.search_objects(
            snapshot_id=snapshot_id,
            version_id=version_id,
            content='',
            node_type=RdmpClient.ITEM_NODE_TYPE,
            visit_event_id=visit_event_id,
        )
        add_items(client.flatten_items(resp))

    # 仍然没有候选，尝试不带访视条件全量拉取
    if not candidates:
        resp = client.search_objects(
            snapshot_id=snapshot_id,
            version_id=version_id,
            content='',
            node_type=RdmpClient.ITEM_NODE_TYPE,
            visit_event_id=None,
        )
        add_items(client.flatten_items(resp))

    return candidates


def build_selector_element(client: RdmpClient, item: dict) -> dict:
    path_nodes = copy.deepcopy(item.get('parentPathList') or [])
    current = copy.deepcopy(item)
    current['parentPathList'] = None
    current['childrens'] = None
    path_nodes.append(current)

    node_type = current.get('nodeType')
    struct_type = STRUCT_TYPE_MAP.get(node_type, 'ITEM')
    context_key = client.next_context_key()

    return {
        'type': 'SELECTOR',
        'selector': {
            'list': path_nodes,
            'properties': 1,
        },
        'contextKey': context_key,
        'path': current.get('fullShortPath') or '',
        'structType': struct_type,
    }


def _flatten_visits(resp: dict) -> list[dict]:
    data = resp.get('data') or {}
    if isinstance(data.get('visitListRespList'), list):
        return data['visitListRespList']
    if isinstance(data, list):
        return data
    return []


def _search_keywords(field_label: str, form_name: str) -> list[str]:
    keys = [field_label]
    if form_name and form_name not in field_label:
        keys.append(form_name)
    return keys


def _score_item(
    item: dict,
    field_label: str,
    form_name: str,
    visit_name: str,
    *,
    data_type: str = '',
    item_group_oid: Optional[str] = None,
) -> int:
    score = 0
    cn_name = (item.get('cnName') or '').strip()
    oid = (item.get('oid') or '').strip()
    abs_path = (item.get('absoluteChinesePath') or '').strip()
    item_type = (item.get('type') or item.get('dataType') or '').strip()

    if data_type:
        if item_type != data_type:
            return 0
        score += 120

    if field_label:
        if cn_name == field_label:
            score += 100
        elif field_label in cn_name or cn_name in field_label:
            score += 60
        elif oid and oid.lower() == field_label.lower():
            score += 50
        elif not data_type:
            return 0
    elif not data_type:
        return 0

    if item_group_oid and not _item_in_group(item, item_group_oid):
        return 0

    if form_name:
        if form_name in abs_path or _path_contains_form(item, form_name):
            score += 40
        else:
            score -= 10

    if visit_name and visit_name in abs_path:
        score += 20

    return score


def _item_in_group(item: dict, item_group_oid: str) -> bool:
    for node in item.get('parentPathList') or []:
        if node.get('nodeType') == 4 and (node.get('oid') or '').strip() == item_group_oid:
            return True
    return False


def _extract_item_group_oid(selector: dict) -> Optional[str]:
    for node in (selector.get('selector') or {}).get('list') or []:
        if node.get('nodeType') == 4:
            oid = (node.get('oid') or '').strip()
            if oid:
                return oid
    return None


def _path_contains_form(item: dict, form_name: str) -> bool:
    for node in item.get('parentPathList') or []:
        if (node.get('cnName') or '').strip() == form_name:
            return True
        if form_name in (node.get('cnName') or ''):
            return True
    return False
