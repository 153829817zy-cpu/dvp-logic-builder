"""统计 NOT_NA 条件中，同表单同访视与多数据点的占比。"""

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


def selector_from(value):
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            return value
        for child in value.values():
            found = selector_from(child)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = selector_from(child)
            if found:
                return found
    return None


def not_na_operands(expression):
    """RDMP 表达式通常为 FUNCTION, LEFT_BRACKET, SELECTOR, RIGHT_BRACKET。"""
    if not isinstance(expression, list):
        return []
    operands = []
    for index, node in enumerate(expression):
        if not isinstance(node, dict) or node.get('type') != 'FUNCTION' or node.get('subType') != 'NOT_NA':
            continue
        selector = selector_from(expression[index + 1:index + 5])
        if selector:
            operands.append(selector)
    return operands


def scope(selector):
    nodes = ((selector.get('selector') or {}).get('list') or [])
    visit = next((node for node in nodes if node.get('nodeType') == 2), {})
    form = next((node for node in nodes if node.get('nodeType') == 3), {})
    field = nodes[-1] if nodes else {}
    return {
        'visit': str(visit.get('uid') or visit.get('oid') or ''),
        'form': str(form.get('uid') or form.get('oid') or ''),
        'field': str(field.get('uid') or field.get('oid') or ''),
        'repeating': any(bool(node.get('repeatability')) for node in nodes if isinstance(node, dict)),
    }


def analyze(source):
    counts = Counter()
    examples = defaultdict(list)
    total_not_na_rules = 0
    scoped_rules = 0
    for row in iter_json_array(source):
        content = decode(row.get('content') or row.get('ruleContent'))
        operands = not_na_operands(content.get('conditionExp') if content else None)
        if not operands:
            continue
        total_not_na_rules += 1
        fields = [scope(item) for item in operands]
        if not all(item['visit'] and item['form'] and item['field'] for item in fields):
            counts['路径信息不足'] += 1
            continue
        scoped_rules += 1
        multi = len(fields) >= 2
        if multi:
            counts['多数据点非空'] += 1
        else:
            counts['单数据点非空'] += 1
        pairs = {(item['visit'], item['form']) for item in fields}
        visits = {item['visit'] for item in fields}
        forms = {item['form'] for item in fields}
        if len(pairs) == 1:
            category = '同表单同访视非空'
        elif len(visits) == 1:
            category = '同访视跨表单非空'
        else:
            category = '跨访视非空'
        counts[category] += 1
        if any(item['repeating'] for item in fields):
            counts['含可重复组非空'] += 1
        if len(examples[category]) < 3:
            examples[category].append({'id': row.get('id'), 'oid': row.get('oid'), 'project_id': row.get('project_id'), 'desc': row.get('desc'), 'operand_count': len(fields)})

    percent = lambda value, base: round(value * 100 / base, 2) if base else 0
    return {
        'source_file': source.name,
        'definition': {
            '多数据点非空': '同一 conditionExp 内包含两个及以上 NOT_NA(字段) 操作数。',
            '同表单同访视非空': '所有 NOT_NA 操作数的访视节点与表单节点均相同。',
        },
        'total_not_na_condition_rules': total_not_na_rules,
        'path_resolved_rule_count': scoped_rules,
        'counts': dict(counts),
        'ratios_among_resolved': {
            '多数据点非空': percent(counts['多数据点非空'], scoped_rules),
            '同表单同访视非空': percent(counts['同表单同访视非空'], scoped_rules),
            '同访视跨表单非空': percent(counts['同访视跨表单非空'], scoped_rules),
            '跨访视非空': percent(counts['跨访视非空'], scoped_rules),
            '含可重复组非空': percent(counts['含可重复组非空'], scoped_rules),
        },
        'examples': dict(examples),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = analyze(args.source)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'total': report['total_not_na_condition_rules'], 'resolved': report['path_resolved_rule_count'], 'ratios': report['ratios_among_resolved']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
