"""将来源规则 AST 中的字段引用解析为当前 RDMP 项目的 selector。"""

from typing import Any

from services.object_resolver import ObjectResolveError, resolve_field, resolve_form, resolve_item_group, resolve_visit
from services.rule_ast import selector_reference
from services.rule_ast_compiler import binding_key


def build_current_project_bindings(
    client,
    ast: dict,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    visit_map: dict[str, int] | None = None,
) -> dict[str, dict]:
    """逐一解析 AST 引用，生成只含当前项目对象的 selector 映射。

    同一来源字段只解析一次。匹配使用 JSON 内的字段、表单、访视名称，真实 UID 和
    path 由 `resolve_field` 从当前版本/快照重新取得；名称存在歧义或字段缺失会抛错，
    由调用方展示给用户，而不是创建一条可能指向错误字段的规则。
    """
    references = _collect_references(ast)
    bindings: dict[str, dict] = {}
    for reference in references:
        key = binding_key(reference)
        if not key or key in bindings:
            continue
        bindings[key] = _resolve_reference(
            client, reference, project_id=project_id, version_id=version_id,
            snapshot_id=snapshot_id, visit_map=visit_map,
        )
    return bindings


def _collect_references(ast: dict) -> list[dict]:
    references: list[dict] = []
    target = ast.get('target')
    if isinstance(target, dict) and target:
        references.append(target)
    for target_spec in ast.get('targets') or []:
        reference = target_spec.get('reference') if isinstance(target_spec, dict) else None
        if isinstance(reference, dict) and reference:
            references.append(reference)
    for expression_key in ('condition', 'assertion'):
        expression = (ast.get(expression_key) or {}).get('expression')
        _walk_selectors(expression, references)
    return references


def _resolve_reference(
    client,
    reference: dict,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    visit_map: dict[str, int] | None,
) -> dict:
    """按来源 selector 的末端节点层级重建当前项目对象。"""
    field = reference.get('field') or {}
    form = reference.get('form') or {}
    visit = reference.get('visit') or {}
    nodes = reference.get('nodes') or []
    node_type = field.get('node_type')
    name = str(field.get('name') or field.get('oid') or '').strip()
    form_name = str(form.get('name') or form.get('oid') or '')
    visit_name = str(visit.get('name') or visit.get('oid') or '')
    group = next((node for node in reversed(nodes) if node.get('node_type') == 4), {})
    group_name = str(group.get('name') or group.get('oid') or '')
    if not name:
        raise ValueError(f'来源规则缺少目标名称，无法重绑定: {key if (key := binding_key(reference)) else "未知引用"}')
    if node_type == 3:
        return resolve_form(
            client, snapshot_id=snapshot_id, version_id=version_id, form_name=name,
            visit_name=visit_name, project_id=project_id, visit_map=visit_map,
        )
    if node_type == 4:
        return resolve_item_group(
            client, snapshot_id=snapshot_id, version_id=version_id, group_name=name,
            form_name=form_name, visit_name=visit_name, project_id=project_id, visit_map=visit_map,
        )
    if node_type == 2:
        return resolve_visit(client, snapshot_id=snapshot_id, version_id=version_id, visit_name=name)
    if node_type != 6:
        raise ObjectResolveError(f'不支持重绑定的目标节点类型: {node_type}')
    return resolve_field(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        project_id=project_id,
        field_label=name,
        # 已发布表达式的字段 OID 是当前快照内消除同名字段歧义的证据。若新
        # 快照替换过 OID，resolve_field 会在同一表单/字段组约束下安全回退到
        # 唯一名称候选；不会把旧 OID 直接复制进新规则。
        field_oid=str(field.get('oid') or ''),
        form_name=form_name,
        group_name=group_name,
        visit_name=visit_name,
        visit_map=visit_map,
    )


def _walk_selectors(value: Any, references: list[dict]) -> None:
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            references.append(selector_reference(value))
            return
        for child in value.values():
            _walk_selectors(child, references)
    elif isinstance(value, list):
        for child in value:
            _walk_selectors(child, references)
