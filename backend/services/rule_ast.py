"""完整 RDMP 规则 JSON 的可绑定抽象语法树（AST）。"""

from typing import Any


def selector_reference(selector: dict) -> dict:
    """从原始 RDMP selector 提取可跨项目匹配的字段引用。

    这里刻意不把原 selector 当作可导入内容：其中的 uid、路径和 contextKey
    都属于来源项目。编译阶段必须依靠这个引用，重新解析成目标项目 selector。
    """
    nodes = ((selector.get('selector') or {}).get('list') or [])
    normalized_nodes = [
        {
            'oid': node.get('oid'), 'uid': node.get('uid'), 'name': node.get('cnName') or node.get('name'),
            'node_type': node.get('nodeType'), 'path': node.get('fullShortPath'),
            'repeatability': bool(node.get('repeatability')),
        }
        for node in nodes if isinstance(node, dict)
    ]
    visit = next((node for node in normalized_nodes if node['node_type'] == 2), {})
    form = next((node for node in normalized_nodes if node['node_type'] == 3), {})
    field = normalized_nodes[-1] if normalized_nodes else {}
    return {
        'path': selector.get('path'),
        'context_key': selector.get('contextKey'),
        'field': field,
        'visit': visit,
        'form': form,
        'repeatability': any(node['repeatability'] for node in normalized_nodes),
        'nodes': normalized_nodes,
    }


def _first_selector(value: Any) -> dict | None:
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            return value
        for child in value.values():
            found = _first_selector(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _first_selector(child)
            if found:
                return found
    return None


def _functions(value: Any, output: list[str]) -> None:
    if isinstance(value, dict):
        if value.get('type') == 'FUNCTION':
            output.append(str(value.get('subType') or value.get('expCode') or 'UNKNOWN'))
        for child in value.values():
            _functions(child, output)
    elif isinstance(value, list):
        for child in value:
            _functions(child, output)


def _not_na_operands(expression: Any) -> list[dict]:
    """读取 RDMP 的 FUNCTION、括号、SELECTOR 线性表达式中的 NOT_NA 操作数。"""
    if not isinstance(expression, list):
        return []
    operands = []
    for index, token in enumerate(expression):
        if not isinstance(token, dict) or token.get('type') != 'FUNCTION' or token.get('subType') != 'NOT_NA':
            continue
        selector = _first_selector(expression[index + 1:index + 5])
        if selector:
            operands.append(selector_reference(selector))
    return operands


def build_rule_ast(content: dict, *, query_text: str = '') -> dict:
    """将完整 content 转成与具体 UID 可分离的规则结构。"""
    condition = content.get('conditionExp')
    result = content.get('resultExp')
    condition_functions: list[str] = []
    result_functions: list[str] = []
    _functions(condition, condition_functions)
    _functions(result, result_functions)
    operands = _not_na_operands(condition) + _not_na_operands(result)
    other_functions = (set(condition_functions) | set(result_functions)) - {'NOT_NA'}
    scopes = {(item['visit'].get('uid') or item['visit'].get('oid'), item['form'].get('uid') or item['form'].get('oid')) for item in operands}
    has_cross_scope = len(scopes) > 1
    has_repeatability = any(item['repeatability'] for item in operands)
    expression_text = f"{content.get('conditionExpStr') or ''} {content.get('resultExpStr') or ''}"
    has_other_logic = bool(other_functions) or any(symbol in expression_text for symbol in (' == ', ' != ', ' > ', ' < ', '&&', '||'))

    if len(operands) == 1 and not has_other_logic:
        writing_pattern = 'PURE_NOT_EMPTY'
    elif len(operands) >= 2 or has_cross_scope or has_repeatability:
        writing_pattern = 'MULTI_DATA_POINT_NOT_EMPTY'
    elif has_other_logic:
        writing_pattern = 'NOT_EMPTY_WITH_OTHER'
    elif len(operands) == 1:
        writing_pattern = 'SINGLE_DATA_POINT_NOT_EMPTY'
    else:
        writing_pattern = 'GENERAL_RULE'

    target = content.get('targetObj') if isinstance(content.get('targetObj'), dict) else {}
    target_specs = []
    # 激活规则使用 targetObjs，每项以 selectObj 承载真实 selector。保留 entry
    # 和 frontStyle，逆向构建时才能保持 RDMP 的激活目标层级与展示方式。
    for raw_target in content.get('targetObjs') or []:
        if not isinstance(raw_target, dict):
            continue
        selector = raw_target.get('selectObj')
        if not isinstance(selector, dict):
            continue
        target_specs.append({
            'reference': selector_reference(selector),
            'entry': raw_target.get('entry', 1),
            'front_style': raw_target.get('frontStyle'),
        })
    if not target and target_specs:
        # 兼容旧消费者：激活规则也提供第一个目标摘要；完整目标列表在 targets。
        target = (content.get('targetObjs') or [{}])[0].get('selectObj') or {}
    return {
        'version': 'rdmp-rule-ast/v2',
        'scene': content.get('scene'),
        'query_text': query_text,
        'trigger_query': content.get('triggerQuery'),
        'iff': content.get('iff'),
        'target': selector_reference(target) if target else {},
        'targets': target_specs,
        'derivation': {
            'complete_nlp': content.get('completeNlp'),
            'condition_expression_string': content.get('conditionExpStr'),
        },
        'guards': [{'type': 'NOT_EMPTY', 'operand': operand} for operand in operands],
        'condition': {'functions': condition_functions, 'expression': condition, 'expression_string': content.get('conditionExpStr')},
        'assertion': {'functions': result_functions, 'expression': result, 'expression_string': content.get('resultExpStr')},
        'writing_pattern': writing_pattern,
        'tags': {
            'has_other_logic': has_other_logic,
            'has_cross_scope': has_cross_scope,
            'has_repeatability': has_repeatability,
            'not_empty_operand_count': len(operands),
        },
    }
