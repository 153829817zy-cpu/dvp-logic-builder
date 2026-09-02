"""将 RDMP 规则详情中的 content 解析为可读、可检索的结构摘要。"""

import json
from collections import Counter
from typing import Any

from services.rule_ast import build_rule_ast


def _as_content(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        # 部分 RDMP 网关会将 content 再序列化一次，继续展开一层。
        return _as_content(parsed) if isinstance(parsed, str) else (parsed if isinstance(parsed, dict) else {})
    return {}


def _unwrap_detail(detail: Any) -> dict:
    """兼容 detail、data.detail、data.rule 等不同 RDMP 响应包装。"""
    current = detail if isinstance(detail, dict) else {}
    for _ in range(3):
        # 网关根节点可能带空 targetObj/logicRule，占位字段不能阻止继续进入 detail。
        if any(current.get(key) not in (None, '', {}) for key in ('content', 'ruleContent', 'targetObj', 'targetObject')):
            break
        nested = next((current.get(key) for key in ('data', 'detail', 'rule', 'logicRule') if isinstance(current.get(key), dict)), None)
        if not nested:
            break
        current = nested
    return current


def _pick(row: dict, *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, ''):
            return value
    return None


def _input_text(expressions: Any) -> str:
    if isinstance(expressions, str):
        return expressions.strip()
    if isinstance(expressions, dict):
        return str(expressions.get('content') or expressions.get('text') or '')
    if not isinstance(expressions, list):
        return ''
    return ''.join(
        str(item.get('content') or '')
        for item in expressions
        if isinstance(item, dict) and item.get('type') == 'INPUT'
    ).strip()


def _as_object(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return _as_content(value)
    return {}


def _selector_summary(selector: Any) -> list[dict]:
    if not isinstance(selector, dict):
        return []
    nodes = selector.get('list')
    if not isinstance(nodes, list):
        return []
    return [
        {
            'oid': node.get('oid'),
            'uid': node.get('uid'),
            'name': _pick(node, 'cnName', 'name'),
            'node_type': node.get('nodeType'),
            'data_type': node.get('dataType'),
            'repeatability': bool(node.get('repeatability')),
            'path': node.get('fullShortPath'),
        }
        for node in nodes if isinstance(node, dict)
    ]


def _find_selectors(value: Any, found: list[dict]) -> None:
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            found.append({
                'path': value.get('path'),
                'context_key': value.get('contextKey'),
                'struct_type': value.get('structType'),
                'nodes': _selector_summary(value.get('selector')),
            })
        for nested in value.values():
            _find_selectors(nested, found)
    elif isinstance(value, list):
        for nested in value:
            _find_selectors(nested, found)


def parse_rule_detail(detail: dict) -> dict:
    """返回详情 content 的稳定摘要；原始详情仍保存在 rule_details.json。"""
    detail = _unwrap_detail(detail)
    content = _as_content(_pick(detail, 'content', 'ruleContent', 'rule_content'))
    # 有的接口直接把规则结构放在详情根节点。
    if not content and any(key in detail for key in ('queryExp', 'resultExp', 'targetObj', 'targetObject')):
        content = detail
    target = _as_object(_pick(content, 'targetObj', 'targetObject', 'target', 'targetSelector'))
    if not target:
        first_target = next((item for item in (content.get('targetObjs') or []) if isinstance(item, dict)), {})
        target = _as_object(first_target.get('selectObj'))
    target_nodes = _selector_summary(target.get('selector') or target.get('targetSelector'))
    target_field = target_nodes[-1] if target_nodes else {}
    target_visit = next((node for node in target_nodes if node.get('node_type') == 2), {})
    target_form = next((node for node in target_nodes if node.get('node_type') == 3), {})
    selectors: list[dict] = []
    for key in ('queryExp', 'conditionExp', 'resultExp', 'targetObjs'):
        _find_selectors(content.get(key), selectors)

    query_text = _input_text(content.get('queryExp')) or _pick(content, 'queryDesc', 'queryDescription', 'query') or _pick(detail, 'desc', 'ruleDesc', 'description')
    ast = build_rule_ast(content, query_text=query_text)
    return {
        'id': _pick(detail, 'id', 'ruleId', '_list_rule_id'),
        'oid': _pick(detail, 'oid', 'ruleOid'),
        'name': _pick(detail, 'name', 'ruleName'),
        'scene': _pick(detail, 'scene', 'ruleScene'),
        'status': _pick(detail, 'status', 'ruleStatus'),
        'content_available': bool(content),
        'content_parse_error': bool(detail.get('_content_parse_error')),
        'query_text': query_text,
        'query_expression': _pick(content, 'queryExpStr', 'queryExpression'),
        'condition_expression': _pick(content, 'conditionExpStr', 'conditionExpression'),
        'result_expression': _pick(content, 'resultExpStr', 'resultExpression'),
        'trigger_query': content.get('triggerQuery'),
        'target': {
            'path': _pick(target, 'path', 'fullPath', 'targetPath'),
            'context_key': target.get('contextKey'),
            'struct_type': target.get('structType'),
            'nodes': target_nodes,
        },
        'target_field': target_field,
        'target_visit': target_visit,
        'target_form': target_form,
        'selectors': selectors,
        'ast': ast,
        'writing_pattern': ast['writing_pattern'],
    }


def build_coverage_report(parsed_rules: list[dict], expected_rule_count: int) -> dict:
    """基于实际拉取的全部详情报告结构覆盖情况，不以固定抽样数量代替。"""
    scene_counts = Counter()
    profiles: dict[tuple, dict] = {}
    missing_content_ids = []

    for rule in parsed_rules:
        scene_counts[str(rule.get('scene') or 'UNKNOWN')] += 1
        if not rule.get('content_available'):
            missing_content_ids.append(rule.get('id'))
            continue

        functions = []
        has_repeating_group = False
        for selector in rule.get('selectors') or []:
            for node in selector.get('nodes') or []:
                has_repeating_group = has_repeating_group or bool(node.get('repeatability'))
        result_expression = str(rule.get('result_expression') or '')
        for name in ('isNA', 'notNA', 'equals', 'notEquals', 'greaterThan', 'lessThan', 'lbIsNormal', 'notLbIsNormal'):
            if name in result_expression:
                functions.append(name)

        signature = (
            bool(rule.get('condition_expression')),
            has_repeating_group,
            tuple(functions) or ('OTHER_OR_RAW',),
        )
        profile = profiles.setdefault(signature, {
            'has_condition': signature[0],
            'has_repeating_group': signature[1],
            'result_function_family': list(signature[2]),
            'count': 0,
            'example_rule_ids': [],
        })
        profile['count'] += 1
        if len(profile['example_rule_ids']) < 3:
            profile['example_rule_ids'].append(rule.get('id'))

    fetched_count = len(parsed_rules)
    return {
        'expected_rule_count': expected_rule_count,
        'detail_fetched_count': fetched_count,
        'detail_coverage_complete': fetched_count == expected_rule_count,
        'content_available_count': fetched_count - len(missing_content_ids),
        'content_missing_count': len(missing_content_ids),
        'content_missing_rule_ids': missing_content_ids[:100],
        'scene_counts': dict(scene_counts),
        'structural_profiles': sorted(profiles.values(), key=lambda item: item['count'], reverse=True),
    }
