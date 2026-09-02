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
    group_name: str = '',
    visit_name: str = '',
    visit_event_id: Optional[int] = None,
    project_id: Optional[int] = None,
    visit_map: Optional[dict[str, int]] = None,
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
        group_name=group_name,
        visit_name=visit_name,
        visit_event_id=visit_event_id,
    )

    if not candidates:
        parts = [f'未找到字段「{field_label}」']
        if form_name:
            parts.append(f'（表单：{form_name}）')
        if group_name:
            parts.append(f'（字段组：{group_name}）')
        if visit_name:
            parts.append(f'（访视：{visit_name}）')
        if visit_event_id is None and visit_name:
            parts.append('；访视未匹配，请检查 DVP 中的访视名称与 RDMP 是否一致')
        raise ObjectResolveError(''.join(parts))

    candidates.sort(key=lambda x: x[0], reverse=True)
    top_score = candidates[0][0]
    top_candidates = [item for score, item in candidates if score == top_score]
    if len(top_candidates) > 1:
        paths = []
        for item in top_candidates[:3]:
            path = item.get('absoluteChinesePath') or item.get('fullShortPath') or ''
            if path:
                paths.append(str(path))
        suffix = f'；候选路径：{"、".join(paths)}' if paths else ''
        raise ObjectResolveError(
            f'字段「{field_label}」存在 {len(top_candidates)} 个同等匹配对象，请补充表单、字段组或访视路径{suffix}'
        )
    return build_selector_element(client, top_candidates[0])


def resolve_form(
    client: RdmpClient, *, snapshot_id: int, version_id: int, form_name: str,
    visit_name: str = '', project_id: Optional[int] = None, visit_map: Optional[dict[str, int]] = None,
) -> dict:
    """解析动态激活的目标表单；必须定位到 FORM 节点，不能用字段替代。"""
    visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)
    if visit_event_id is None and visit_name and project_id is not None:
        visit_map = visit_map or build_visit_map(client, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id)
        visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)
    resp = client.search_objects(snapshot_id=snapshot_id, version_id=version_id, content=form_name,
                                 node_type=RdmpClient.FORM_NODE_TYPE, visit_event_id=visit_event_id)
    candidates = client.flatten_items(resp)
    exact = [item for item in candidates if (item.get('cnName') or '').strip() == form_name]
    if not exact:
        exact = [item for item in candidates if form_name in (item.get('cnName') or '')]
    if exact:
        return build_selector_element(client, exact[0])

    # RDMP 的 promptlistinver 在部分环境不直接返回 FORM 节点；回退为检索
    # 该表单下的 ITEM，再沿 parentPathList 精确回溯到 FORM，不能伪造路径。
    items = client.flatten_items(client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content=form_name,
        node_type=RdmpClient.ITEM_NODE_TYPE, visit_event_id=visit_event_id,
    ))
    if not items:
        items = client.flatten_items(client.search_objects(
            snapshot_id=snapshot_id, version_id=version_id, content='',
            node_type=RdmpClient.ITEM_NODE_TYPE, visit_event_id=visit_event_id,
        ))
    for item in items:
        path = item.get('parentPathList') or []
        for index, node in enumerate(path):
            if node.get('nodeType') == RdmpClient.FORM_NODE_TYPE and (node.get('cnName') or '').strip() == form_name:
                form = copy.deepcopy(node)
                form['parentPathList'] = copy.deepcopy(path[:index])
                return build_selector_element(client, form)
    raise ObjectResolveError(f'未找到动态激活目标表单「{form_name}」')


def resolve_visit(
    client: RdmpClient, *, snapshot_id: int, version_id: int, visit_name: str,
) -> dict:
    """解析动态激活的访视目标，必须取得 RDMP 返回的完整 EVENT selector。"""
    visit_name = (visit_name or '').strip()
    if not visit_name:
        raise ObjectResolveError('动态激活目标访视为空')
    response = client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content=visit_name,
        node_type=RdmpClient.VISIT_NODE_TYPE,
    )
    candidates = client.flatten_items(response)
    exact = [
        item for item in candidates
        if item.get('nodeType') == RdmpClient.VISIT_NODE_TYPE
        and (item.get('cnName') or item.get('visitEventName') or '').strip() == visit_name
    ]
    if not exact:
        exact = [
            item for item in candidates
            if item.get('nodeType') == RdmpClient.VISIT_NODE_TYPE
            and visit_name in (item.get('cnName') or item.get('visitEventName') or '')
        ]
    if not exact:
        raise ObjectResolveError(f'未找到动态激活目标访视「{visit_name}」')
    return build_selector_element(client, exact[0])


def resolve_item_group(
    client: RdmpClient, *, snapshot_id: int, version_id: int, group_name: str,
    form_name: str = '', visit_name: str = '', project_id: Optional[int] = None,
    visit_map: Optional[dict[str, int]] = None,
) -> dict:
    """解析动态激活目标字段组，返回以 ITEM_GROUP 为末端的真实 selector。"""
    group_name = (group_name or '').strip()
    if not group_name:
        raise ObjectResolveError('动态激活目标字段组为空')
    visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)
    if visit_event_id is None and visit_name and project_id is not None:
        visit_map = visit_map or build_visit_map(client, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id)
        visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)

    direct = client.flatten_items(client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content=group_name,
        node_type=4, visit_event_id=visit_event_id,
    ))
    for item in direct:
        if item.get('nodeType') == 4 and _structure_matches(item, group_name, form_name):
            return build_selector_element(client, item)

    items = client.flatten_items(client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content=group_name,
        node_type=RdmpClient.ITEM_NODE_TYPE, visit_event_id=visit_event_id,
    ))
    if not items:
        items = client.flatten_items(client.search_objects(
            snapshot_id=snapshot_id, version_id=version_id, content='',
            node_type=RdmpClient.ITEM_NODE_TYPE, visit_event_id=visit_event_id,
        ))
    for item in items:
        path = item.get('parentPathList') or []
        for index, node in enumerate(path):
            if node.get('nodeType') != 4 or not _structure_matches(node, group_name, form_name, path):
                continue
            group = copy.deepcopy(node)
            group['parentPathList'] = copy.deepcopy(path[:index])
            return build_selector_element(client, group)
    raise ObjectResolveError(f'未找到动态激活目标字段组「{group_name}」')


def resolve_forms_in_visit(
    client: RdmpClient, *, snapshot_id: int, version_id: int, visit_name: str,
    project_id: Optional[int] = None, visit_map: Optional[dict[str, int]] = None,
) -> list[dict]:
    """解析指定访视下的全部表单，逐个返回真实 FORM selector。"""
    visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)
    if visit_event_id is None and project_id is not None:
        visit_map = visit_map or build_visit_map(client, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id)
        visit_event_id = resolve_visit_event_id(visit_name, visit_map=visit_map)
    if visit_event_id is None:
        raise ObjectResolveError(f'未找到访视「{visit_name}」，无法批量激活表单')

    candidates: list[dict] = []
    direct = client.flatten_items(client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content='',
        node_type=RdmpClient.FORM_NODE_TYPE, visit_event_id=visit_event_id,
    ))
    for item in direct:
        if item.get('nodeType') == RdmpClient.FORM_NODE_TYPE:
            candidates.append(item)

    items = client.flatten_items(client.search_objects(
        snapshot_id=snapshot_id, version_id=version_id, content='',
        node_type=RdmpClient.ITEM_NODE_TYPE, visit_event_id=visit_event_id,
    ))
    for item in items:
        path = item.get('parentPathList') or []
        for index, node in enumerate(path):
            if node.get('nodeType') != RdmpClient.FORM_NODE_TYPE:
                continue
            form = copy.deepcopy(node)
            form['parentPathList'] = copy.deepcopy(path[:index])
            candidates.append(form)

    unique: dict[tuple, dict] = {}
    for form in candidates:
        path = form.get('parentPathList') or []
        key = (
            form.get('id') or form.get('oid') or form.get('cnName'),
            tuple((node.get('id') or node.get('oid') or node.get('cnName')) for node in path),
        )
        unique.setdefault(key, form)
    if not unique:
        raise ObjectResolveError(f'访视「{visit_name}」下未找到可激活表单')
    return [build_selector_element(client, form) for form in unique.values()]


def resolve_forms_in_visit_range(
    client: RdmpClient, *, snapshot_id: int, version_id: int, start_visit: str, end_visit: str,
    project_id: int,
) -> list[dict]:
    """按 RDMP 访视返回顺序展开闭区间；范围端点必须精确且唯一。"""
    visits = _flatten_visits(client.list_visits(
        project_id=project_id, version_id=version_id, snapshot_id=snapshot_id,
    ))
    names = [(visit.get('cnName') or visit.get('visitEventName') or '').strip() for visit in visits]
    if names.count(start_visit) != 1 or names.count(end_visit) != 1:
        raise ObjectResolveError('访视范围的起止名称必须与 RDMP 访视名称精确且唯一匹配')
    start_index, end_index = names.index(start_visit), names.index(end_visit)
    if start_index > end_index:
        raise ObjectResolveError('访视范围起点位于终点之后，请检查 DVP 中的访视顺序')
    visit_map = {
        name: int(visit.get('id') or visit.get('visitEventId'))
        for name, visit in zip(names, visits)
        if name and (visit.get('id') or visit.get('visitEventId')) is not None
    }
    targets: list[dict] = []
    for visit_name in names[start_index:end_index + 1]:
        targets.extend(resolve_forms_in_visit(
            client, snapshot_id=snapshot_id, version_id=version_id, visit_name=visit_name,
            project_id=project_id, visit_map=visit_map,
        ))
    if not targets:
        raise ObjectResolveError('访视范围内未找到可激活表单')
    return targets


def _collect_field_candidates(
    client: RdmpClient,
    *,
    snapshot_id: int,
    version_id: int,
    field_label: str,
    form_name: str,
    group_name: str,
    visit_name: str,
    visit_event_id: Optional[int],
) -> list[tuple[int, dict]]:
    candidates: list[tuple[int, dict]] = []
    seen_ids: set[tuple] = set()

    def add_items(items: list[dict]):
        for item in items:
            if group_name and not _path_contains_group(item, group_name):
                continue
            # 同一个字段 OID 可以出现在不同访视/表单路径中；只以 OID 去重会把
            # 本应提示给用户的歧义候选吞掉。
            path = item.get('parentPathList') or []
            item_id = (
                str(item.get('id') or item.get('uid') or item.get('oid') or id(item)),
                tuple(str(node.get('id') or node.get('uid') or node.get('oid') or node.get('cnName') or '') for node in path),
            )
            score = _score_item(item, field_label, form_name, visit_name)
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


def _score_item(item: dict, field_label: str, form_name: str, visit_name: str) -> int:
    score = 0
    cn_name = (item.get('cnName') or '').strip()
    oid = (item.get('oid') or '').strip()
    abs_path = (item.get('absoluteChinesePath') or '').strip()

    if cn_name == field_label:
        score += 100
    elif field_label in cn_name or cn_name in field_label:
        score += 60
    elif oid and oid.lower() == field_label.lower():
        score += 50
    else:
        return 0

    if form_name:
        if form_name in abs_path or _path_contains_form(item, form_name):
            score += 40
        else:
            # 表单名不匹配只轻微扣分，避免字段名完全匹配时被误过滤
            score -= 10

    if visit_name and visit_name in abs_path:
        score += 20

    return score


def _path_contains_form(item: dict, form_name: str) -> bool:
    for node in item.get('parentPathList') or []:
        if (node.get('cnName') or '').strip() == form_name:
            return True
        if form_name in (node.get('cnName') or ''):
            return True
    return False


def _path_contains_group(item: dict, group_name: str) -> bool:
    """仅接受位于指定字段组下的字段，防止同名字段绑定到其他重复实例结构。"""
    group_name = (group_name or '').strip()
    if not group_name:
        return True
    for node in item.get('parentPathList') or []:
        if node.get('nodeType') != 4:  # ITEM_GROUP
            continue
        name = (node.get('cnName') or '').strip()
        if name == group_name or group_name in name:
            return True
    return False


def _structure_matches(node: dict, group_name: str, form_name: str, path: Optional[list] = None) -> bool:
    if (node.get('cnName') or '').strip() != group_name:
        return False
    if not form_name:
        return True
    nodes = path if path is not None else (node.get('parentPathList') or [])
    return any(n.get('nodeType') == RdmpClient.FORM_NODE_TYPE and (n.get('cnName') or '').strip() == form_name for n in nodes)
