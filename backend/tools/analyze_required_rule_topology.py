"""按真实 selector 路径细分 IS_NA（必填/缺失）规则的自动建库能力。

本工具不从中文名称猜测表单范围，而是以 09 完整规则 JSON 的 targetObj、
resultExp 和 conditionExp 的节点路径为准。输出用于确定 DVP 正向模板与
JSON 逆向构建各自还需补齐的能力。
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from sample_complete_rules import iter_json_array


def decode(value):
    for _ in range(2):
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def first_selector(value):
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            return value
        for child in value.values():
            found = first_selector(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = first_selector(child)
            if found:
                return found
    return None


def function_operands(expression, function_name):
    """取得 function(selector) 形式中的 selector 操作数。"""
    if not isinstance(expression, list):
        return []
    operands = []
    for index, node in enumerate(expression):
        if not isinstance(node, dict) or node.get('type') != 'FUNCTION':
            continue
        if str(node.get('subType') or node.get('expCode') or '') != function_name:
            continue
        selector = first_selector(expression[index + 1:index + 5])
        if selector:
            operands.append(selector)
    return operands


def all_selectors(value):
    result = []
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            result.append(value)
        else:
            for child in value.values():
                result.extend(all_selectors(child))
    elif isinstance(value, list):
        for child in value:
            result.extend(all_selectors(child))
    return result


def functions_in(value):
    result = []
    if isinstance(value, dict):
        if value.get('type') == 'FUNCTION':
            result.append(str(value.get('subType') or value.get('expCode') or 'UNKNOWN'))
        for child in value.values():
            result.extend(functions_in(child))
    elif isinstance(value, list):
        for child in value:
            result.extend(functions_in(child))
    return result


def selector_scope(selector):
    nodes = ((selector.get('selector') or {}).get('list') or [])
    visit = next((node for node in nodes if node.get('nodeType') == 2), {})
    form = next((node for node in nodes if node.get('nodeType') == 3), {})
    field = next((node for node in reversed(nodes) if node.get('nodeType') == 6), {})
    return {
        'visit': str(visit.get('uid') or visit.get('oid') or ''),
        'form': str(form.get('uid') or form.get('oid') or ''),
        'field': str(field.get('uid') or field.get('oid') or ''),
        'repeat': any(bool(node.get('repeatability')) for node in nodes if isinstance(node, dict)),
    }


def target_context(scope):
    return '可重复表单/字段组目标' if scope['repeat'] else '普通表单目标'


def relation_to_target(target, conditions):
    if not conditions:
        return '无条件'
    pairs = {(item['visit'], item['form']) for item in conditions}
    visits = {item['visit'] for item in conditions}
    forms = {item['form'] for item in conditions}
    if pairs == {(target['visit'], target['form'])}:
        if target['repeat'] or any(item['repeat'] for item in conditions):
            return '同访视同表单（含可重复组）'
        return '同访视同表单'
    if visits == {target['visit']}:
        return '同访视跨表单'
    if forms == {target['form']}:
        return '不同访视的相同表单'
    return '跨访视跨表单'


def condition_shape(expression, selectors):
    if not expression:
        return '无条件'
    functions = set(functions_in(expression))
    selector_count = len({(item['visit'], item['form'], item['field']) for item in selectors})
    text = json.dumps(expression, ensure_ascii=False)
    has_equal = 'EQUAL' in text or 'NOT_EQUAL' in text
    if functions == {'NOT_NA'}:
        return '单字段非空条件' if selector_count == 1 else '多字段非空条件'
    if not functions and has_equal:
        return '单字段等值条件' if selector_count == 1 else '多字段等值/逻辑组合条件'
    if functions:
        return '含函数条件：' + '+'.join(sorted(functions))
    return '其他条件表达式'


def forward_capability(target_count, context, relation, shape):
    """当前 DVP 文本正向构建能力，不等同于 JSON 逆向编译能力。"""
    if target_count != 1:
        return '待实现：一条规则多个缺失目标'
    if relation == '无条件':
        return '已支持：无条件必填'
    if shape == '单字段等值条件':
        if relation in ('同访视同表单', '同访视同表单（含可重复组）'):
            return '已支持：同表单单条件必填'
        return '已支持：显式路径跨表单/跨访视条件必填'
    if shape == '单字段非空条件':
        return '已支持：非空作为必填条件'
    if shape.startswith('含函数条件：INCLUDE'):
        return '已支持：INCLUDE 作为必填条件'
    if shape == '多字段等值/逻辑组合条件':
        return '部分支持：明确 AND 多条件必填'
    if shape == '多字段非空条件':
        return '已支持：明确 AND 多字段非空条件'
    return '待实现：复杂条件表达式'


def capability_category(context, relation, shape):
    """面向自动建库排期的互斥主分类。

    分类名同时描述目标承载位置与需要的构建能力，例如“跨访视跨表单-非空+
    条件”，避免单独的“普通表单/跨访视/INCLUDE”统计彼此重叠、无法排优先级。
    """
    if shape.startswith('含函数条件：INCLUDE'):
        return '非空 + INCLUDE 条件核查'
    if relation == '不同访视的相同表单':
        return '跨访视同表单-非空 + 条件'
    if relation == '跨访视跨表单':
        return '跨访视跨表单-非空 + 条件'
    if relation == '同访视跨表单':
        return '同访视跨表单-非空 + 条件'
    if shape == '单字段非空条件':
        return '非空 + 单字段非空条件'
    if shape == '多字段非空条件':
        return '非空 + 多字段非空条件'
    if shape in ('多字段等值/逻辑组合条件', '其他条件表达式') or shape.startswith('含函数条件：'):
        return '非空 + 多条件/复杂函数'
    if context == '可重复表单/字段组目标':
        return '可重复表单/字段组-非空 + 等值条件' if relation != '无条件' else '可重复表单/字段组-非空核查'
    return '普通表单-字段非空 + 等值条件' if relation != '无条件' else '普通表单-字段非空核查'


def add_example(bucket, key, row, target_count, relation, shape):
    if len(bucket[key]) < 3:
        bucket[key].append({
            'id': row.get('id'),
            'oid': row.get('oid'),
            'project_id': row.get('project_id'),
            'desc': row.get('desc'),
            'target_count': target_count,
            'condition_relation': relation,
            'condition_shape': shape,
        })


def analyze(source):
    total = 0
    target_contexts = Counter()
    relations = Counter()
    shapes = Counter()
    capabilities = Counter()
    recommended_categories = Counter()
    combinations = Counter()
    examples = defaultdict(list)
    category_examples = defaultdict(list)

    for row in iter_json_array(source):
        content = decode(row.get('content') or row.get('ruleContent'))
        if content.get('scene') != 'LOGIC_CHECK':
            continue
        result = content.get('resultExp')
        targets = function_operands(result, 'IS_NA')
        if not targets:
            continue
        target = selector_scope(targets[0])
        condition = content.get('conditionExp')
        condition_scopes = [selector_scope(item) for item in all_selectors(condition)]
        relation = relation_to_target(target, condition_scopes)
        shape = condition_shape(condition, condition_scopes)
        context = target_context(target)
        capability = forward_capability(len(targets), context, relation, shape)
        category = capability_category(context, relation, shape)

        total += 1
        target_contexts[context] += 1
        relations[relation] += 1
        shapes[shape] += 1
        capabilities[capability] += 1
        recommended_categories[category] += 1
        combinations[f'{context} × {relation} × {shape} × {len(targets)}目标'] += 1
        add_example(examples, capability, row, len(targets), relation, shape)
        add_example(category_examples, category, row, len(targets), relation, shape)

    percent = lambda value: round(value * 100 / total, 2) if total else 0
    summarize = lambda counter: {
        key: {'count': value, 'percent': percent(value)} for key, value in counter.most_common()
    }
    return {
        'source_file': source.name,
        'total_is_na_required_rules': total,
        'classification_dimensions': {
            '目标位置': '普通表单目标 / 可重复表单或字段组目标',
            '条件关系': '无条件、同访视同表单、同访视跨表单、不同访视的相同表单、跨访视跨表单',
            '条件写法': '等值、单/多字段非空、含函数等',
            '目标数量': '单目标 / 同一规则多个缺失目标',
        },
        'target_context_distribution': summarize(target_contexts),
        'condition_relation_distribution': summarize(relations),
        'condition_shape_distribution': summarize(shapes),
        'forward_build_capability': summarize(capabilities),
        'recommended_capability_categories': summarize(recommended_categories),
        'examples_by_recommended_category': dict(category_examples),
        'topology_combinations_top_30': summarize(Counter(dict(combinations.most_common(30)))),
        'examples_by_forward_capability': dict(examples),
        'notes': [
            '“已支持”仅指当前 DVP 正向构建器能按明确模板生成并提交 grammarCheck；不表示医学语义已审核。',
            '跨表单/跨访视条件必须写成 [访视=...；表单=...；字段=...]，系统不会根据相同字段名猜测路径。',
            '多条件当前支持以“且/并且”明确连接的 AND；嵌套、跨子句 OR 及其他函数条件仍需人工。',
            'JSON 逆向编译可保留 IS_NA 与来源 conditionExp 的 token 结构，但仍要求当前项目中每个 selector 路径均能重新解析。',
            '重复性通过 selector 节点 repeatability 判断；不依赖文本中的 ※ 标记。',
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = analyze(args.source)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'total': report['total_is_na_required_rules'],
        'forward_build_capability': report['forward_build_capability'],
        'output_file': str(args.output),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
