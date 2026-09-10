import copy
import re
from typing import Optional

from services.rdmp_client import RdmpClient
from services.visit_scope import ALL_EVENT_GROUPS, PLANNED_VISITS, visit_scope_mode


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
    field_oid: str = '',
    form_oid: str = '',
    group_oid: str = '',
    visit_scope: str = '',
) -> dict:
    field_label = (field_label or '').strip()
    if not field_label:
        raise ObjectResolveError('字段标签为空')

    # ``*`` 只适用于 DVP 明确的全访视范围。不要把两个普通访视误放大为全项目；
    # 也不要把同名字段的歧义当作通配范围。
    scope_mode = (
        visit_scope if visit_scope in (ALL_EVENT_GROUPS, PLANNED_VISITS)
        else visit_scope_mode(visit_name)
    )
    all_visits = scope_mode in (ALL_EVENT_GROUPS, PLANNED_VISITS)
    if all_visits:
        visit_name = ''
        visit_event_id = None

    if visit_event_id is None and not all_visits:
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
        field_oid=field_oid,
    )

    if field_oid:
        candidates = [
            (score, item) for score, item in candidates
            if str(item.get('oid') or '') == str(field_oid)
            and _path_contains_oid(item, form_oid, node_type=3)
            and _path_contains_oid(item, group_oid, node_type=4)
        ]

    if not candidates:
        parts = [f'未找到字段「{field_label}」']
        if field_oid:
            parts.append(f'（已发布规则提示字段 OID：{field_oid}）')
        if form_name:
            parts.append(f'（表单：{form_name}）')
        if group_name:
            parts.append(f'（字段组：{group_name}）')
        if visit_name:
            parts.append(f'（访视：{visit_name}）')
        if visit_event_id is None and visit_name:
            parts.append('；访视未匹配，请检查 DVP 中的访视名称与 RDMP 是否一致')
        raise ObjectResolveError(''.join(parts))

    if all_visits:
        return _resolve_all_visits_field(
            client, candidates, field_label, form_name, group_name, scope_mode=scope_mode,
        )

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


def _resolve_all_visits_field(
    client: RdmpClient,
    candidates: list[tuple[int, dict]],
    field_label: str,
    form_name: str,
    group_name: str,
    *,
    scope_mode: str,
) -> dict:
    """从同一结构的多个访视实例构造 RDMP 的全访视 selector。

    不能只要名称相同就通配：候选必须全部是同一字段、同一表单/字段组结构，且至少
    覆盖两个访视实例。若 RDMP 搜索已直接返回 ``*`` 路径，则优先原样使用该对象。
    """
    candidates.sort(key=lambda item: item[0], reverse=True)
    top_score = candidates[0][0]
    top_items = [item for score, item in candidates if score == top_score]
    wildcard_items = [item for item in top_items if _has_wildcard_path(item, scope_mode)]
    if wildcard_items:
        signatures = {_schema_signature(item) for item in wildcard_items}
        if len(signatures) == 1:
            return build_selector_element(client, wildcard_items[0])

    signatures = {_schema_signature(item) for item in top_items}
    if len(top_items) < 2 or len(signatures) != 1:
        raise ObjectResolveError(
            f'字段「{field_label}」不能安全生成全访视路径：目标表单、字段组或字段结构不唯一'
            + (f'（表单：{form_name}）' if form_name else '')
            + (f'（字段组：{group_name}）' if group_name else '')
        )
    if scope_mode == PLANNED_VISITS:
        planned_items = [item for item in top_items if _is_planned_event_group(item)]
        if not planned_items:
            raise ObjectResolveError(
                f'字段「{field_label}」未找到计划内访视对象，不能安全生成 JHNFS/* 目标路径'
            )
        return _make_all_visits_selector(client, planned_items[0], all_event_groups=False)
    return _make_all_visits_selector(client, top_items[0], all_event_groups=True)


def _has_wildcard_path(item: dict, scope_mode: str) -> bool:
    path = str(item.get('fullShortPath') or '')
    nodes = item.get('parentPathList') or []
    has_wildcard_visit = '/*/' in path or any(
        node.get('nodeType') == RdmpClient.VISIT_NODE_TYPE and node.get('oid') == '*'
        for node in nodes if isinstance(node, dict)
    )
    if not has_wildcard_visit:
        return False
    if scope_mode == ALL_EVENT_GROUPS:
        return path.startswith('*/*/')
    return bool(re.match(r'^[^*/]+/\*/', path)) and not path.startswith('*/*/')


def _is_planned_event_group(item: dict) -> bool:
    """只在真实的计划内事件组下构造 ``JHNFS/*``，不猜测事件组 OID。"""
    for node in item.get('parentPathList') or []:
        if node.get('nodeType') != 1:
            continue
        oid = str(node.get('oid') or '')
        name = str(node.get('cnName') or '')
        return oid == 'JHNFS' or '计划内' in name
    return False


def _schema_signature(item: dict) -> tuple:
    """去掉事件组/访视实例后的结构签名，用于拒绝跨表单同名字段。"""
    nodes = list(item.get('parentPathList') or []) + [item]
    return tuple(
        (node.get('nodeType'), str(node.get('uid') or node.get('oid') or ''), str(node.get('oid') or ''))
        for node in nodes
        if isinstance(node, dict) and node.get('nodeType') not in (1, RdmpClient.VISIT_NODE_TYPE)
    )


def _make_all_visits_selector(client: RdmpClient, item: dict, *, all_event_groups: bool) -> dict:
    """以 RDMP 搜索返回的真实节点为底稿，生成 ``*/*`` 或 ``JHNFS/*`` 范围。"""
    selector = build_selector_element(client, item)
    nodes = (selector.get('selector') or {}).get('list') or []
    category_index = next((i for i, node in enumerate(nodes) if node.get('nodeType') == 1), None)
    visit_index = next((i for i, node in enumerate(nodes) if node.get('nodeType') == RdmpClient.VISIT_NODE_TYPE), None)
    if category_index is None or visit_index is None:
        raise ObjectResolveError('RDMP 未返回事件组和访视节点，无法生成全访视目标路径')

    for index, node in enumerate(nodes):
        path = str(node.get('fullShortPath') or '')
        if path:
            segments = path.split('/')
            if all_event_groups and len(segments) > category_index:
                segments[category_index] = '*'
            if len(segments) > visit_index:
                segments[visit_index] = '*'
            node['fullShortPath'] = '/'.join(segments)
        tree_id = str(node.get('treeId') or '')
        if tree_id:
            parts = tree_id.split('~')
            if all_event_groups and len(parts) > category_index + 1:
                parts[category_index + 1] = '*'
            if len(parts) > visit_index + 1:
                parts[visit_index + 1] = '*'
            node['treeId'] = '~'.join(parts)
        tree_pid = str(node.get('treePid') or '')
        if tree_pid:
            parts = tree_pid.split('~')
            if all_event_groups and len(parts) > category_index + 1:
                parts[category_index + 1] = '*'
            if len(parts) > visit_index + 1:
                parts[visit_index + 1] = '*'
            node['treePid'] = '~'.join(parts)

    wildcard_indexes = (category_index, visit_index) if all_event_groups else (visit_index,)
    for index in wildcard_indexes:
        node = nodes[index]
        node['oid'] = '*'
        node['cnName'] = '所有'
        node.pop('uid', None)
        node.pop('id', None)
        node['nodeChoseName'] = '*EG' if node.get('nodeType') == 1 else '*E'
        node['asIcon'] = '*s'

    names = [str(node.get('cnName') or node.get('oid') or '') for node in nodes]
    for index, node in enumerate(nodes):
        node['absoluteChinesePath'] = '/'.join(names[:index + 1])
    selector['path'] = str(nodes[-1].get('fullShortPath') or '')
    return selector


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
    field_oid: str = '',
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
            score = _score_item(item, field_label, form_name, visit_name, field_oid=field_oid)
            if score <= 0 or item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            candidates.append((score, item))

    for keyword in _search_keywords(field_label, form_name, field_oid):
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


def apply_relative_selector_template(selector: dict, template_path: str) -> dict:
    """把当前快照重新解析出的 selector 改写为已发布规则的相对路径结构。

    只接受 RDMP 的 ``$EG/$E/$F/$IG`` 上下文占位符。节点 OID/UID 均来自
    ``selector`` 当前解析结果；模板只决定哪些层级使用“当前”，不会复用旧
    selector 的 UID 或 contextKey。
    """
    path = str(template_path or '').strip()
    if not path.startswith('$'):
        return selector
    segments = path.split('/')
    result = copy.deepcopy(selector)
    nodes = (result.get('selector') or {}).get('list') or []
    if len(nodes) != len(segments):
        raise ObjectResolveError('已发布规则的相对路径层级与当前对象结构不一致')

    token_types = {'$EG': 1, '$E': 2, '$F': 3, '$IG': 4}
    built: list[str] = []
    for node, segment in zip(nodes, segments):
        built.append(segment)
        base_token = segment[:-3] if segment.endswith('[$]') else segment
        expected_type = token_types.get(base_token)
        if expected_type is not None:
            if node.get('nodeType') != expected_type:
                raise ObjectResolveError(f'相对路径节点 {segment} 与当前对象类型不一致')
            node['cnName'] = '当前'
            node['frontAuxiliarySymbols'] = '$'
            node['behindAuxiliarySymbols'] = '[$]' if segment.endswith('[$]') else ''
            node['nodeChoseName'] = segment
            node['asIcon'] = '*s'
            if expected_type in (1, 2):
                node['oid'] = '*'
                node.pop('uid', None)
                node.pop('id', None)
        node['fullShortPath'] = '/'.join(built)
    result['path'] = path
    return result


def _flatten_visits(resp: dict) -> list[dict]:
    data = resp.get('data') or {}
    if isinstance(data.get('visitListRespList'), list):
        return data['visitListRespList']
    if isinstance(data, list):
        return data
    return []


def _search_keywords(field_label: str, form_name: str, field_oid: str = '') -> list[str]:
    keys = [field_oid, field_label] if field_oid else [field_label]
    if form_name and form_name not in field_label:
        keys.append(form_name)
    return keys


def _score_item(item: dict, field_label: str, form_name: str, visit_name: str, *, field_oid: str = '') -> int:
    score = 0
    cn_name = (item.get('cnName') or '').strip()
    oid = (item.get('oid') or '').strip()
    abs_path = (item.get('absoluteChinesePath') or '').strip()

    if field_oid and oid == field_oid:
        score += 200
    elif cn_name == field_label:
        score += 100
    elif field_label in cn_name or cn_name in field_label:
        score += 60
    elif oid and oid.lower() == field_label.lower():
        score += 50
    else:
        return 0

    if form_name:
        if _path_contains_form(item, form_name):
            score += 40
        else:
            # 表单名不匹配只轻微扣分，避免字段名完全匹配时被误过滤
            score -= 10

    if visit_name and visit_name in abs_path:
        score += 20

    return score


def _path_contains_oid(item: dict, oid: str, *, node_type: int) -> bool:
    """空提示不限制；非空提示必须与当前快照返回的结构节点一致。"""
    if not oid:
        return True
    return any(
        node.get('nodeType') == node_type and str(node.get('oid') or '') == str(oid)
        for node in item.get('parentPathList') or [] if isinstance(node, dict)
    )


def _path_contains_form(item: dict, form_name: str) -> bool:
    variants = _form_name_variants(form_name)
    for node in item.get('parentPathList') or []:
        name = (node.get('cnName') or '').strip()
        node_variants = _form_name_variants(name)
        if any(candidate in node_variants for candidate in variants):
            return True
    return False


def _form_name_variants(name: str) -> set[str]:
    """表单名称仅做确定性规范化，不把不相近的名称误认为同一表单。"""
    raw = re.sub(r'\s+', '', str(name or '')).replace('（', '(').replace('）', ')')
    if not raw:
        return set()
    values = {raw}
    # DVP 常把“表”写在表单名末尾，而 RDMP 通常不带该后缀。
    if raw.endswith('表') and len(raw) > 1:
        values.add(raw[:-1])
    # “血生化（V0）/血生化”是 DVP 对同类表单的精确枚举，分别与 RDMP 表单比较。
    if '/' in raw:
        values.update(part for part in raw.split('/') if part)
    return values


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
