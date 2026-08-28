"""将来源规则 AST 中的字段引用解析为当前 RDMP 项目的 selector。"""

from typing import Any

from services.object_resolver import resolve_field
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
        field = reference.get('field') or {}
        form = reference.get('form') or {}
        visit = reference.get('visit') or {}
        field_label = str(field.get('name') or field.get('oid') or '').strip()
        if not field_label:
            raise ValueError(f'来源规则缺少字段名称，无法重绑定: {key}')
        bindings[key] = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            project_id=project_id,
            field_label=field_label,
            form_name=str(form.get('name') or form.get('oid') or ''),
            visit_name=str(visit.get('name') or visit.get('oid') or ''),
            visit_map=visit_map,
        )
    return bindings


def _collect_references(ast: dict) -> list[dict]:
    references: list[dict] = []
    target = ast.get('target')
    if isinstance(target, dict) and target:
        references.append(target)
    for expression_key in ('condition', 'assertion'):
        expression = (ast.get(expression_key) or {}).get('expression')
        _walk_selectors(expression, references)
    return references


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
