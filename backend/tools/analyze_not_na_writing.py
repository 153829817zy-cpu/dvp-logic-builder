"""按规则写法而非技术节点统计 NOT_NA（非空）规则。"""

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


def find_functions(value, functions):
    if isinstance(value, dict):
        if value.get('type') == 'FUNCTION':
            functions.append(str(value.get('subType') or value.get('expCode') or 'UNKNOWN'))
        for child in value.values():
            find_functions(child, functions)
    elif isinstance(value, list):
        for child in value:
            find_functions(child, functions)


def selector_from(value):
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            return value
        for child in value.values():
            result = selector_from(child)
            if result:
                return result
    elif isinstance(value, list):
        for child in value:
            result = selector_from(child)
            if result:
                return result
    return None


def not_na_operands(expression):
    if not isinstance(expression, list):
        return []
    result = []
    for index, node in enumerate(expression):
        if isinstance(node, dict) and node.get('type') == 'FUNCTION' and node.get('subType') == 'NOT_NA':
            selector = selector_from(expression[index + 1:index + 5])
            if selector:
                result.append(selector)
    return result


def selector_scope(selector):
    nodes = ((selector.get('selector') or {}).get('list') or [])
    visit = next((node for node in nodes if node.get('nodeType') == 2), {})
    form = next((node for node in nodes if node.get('nodeType') == 3), {})
    return (
        str(visit.get('uid') or visit.get('oid') or ''),
        str(form.get('uid') or form.get('oid') or ''),
        any(bool(node.get('repeatability')) for node in nodes if isinstance(node, dict)),
    )


def add_example(examples, key, row):
    if len(examples[key]) < 3:
        examples[key].append({'id': row.get('id'), 'oid': row.get('oid'), 'project_id': row.get('project_id'), 'desc': row.get('desc')})


def analyze(source):
    primary = Counter()
    tags = Counter()
    examples = defaultdict(list)
    total = 0
    for row in iter_json_array(source):
        content = decode(row.get('content') or row.get('ruleContent'))
        if not content:
            continue
        condition = content.get('conditionExp')
        result = content.get('resultExp')
        operands = not_na_operands(condition) + not_na_operands(result)
        if not operands:
            continue
        total += 1
        functions = []
        find_functions(condition, functions)
        find_functions(result, functions)
        other_functions = set(functions) - {'NOT_NA'}
        scopes = [selector_scope(item) for item in operands]
        pairs = {(visit, form) for visit, form, _ in scopes}
        is_repeat = any(repeat for _, _, repeat in scopes)
        is_cross = len(pairs) > 1
        is_multi = len(operands) >= 2 or is_repeat or is_cross
        # 除 NOT_NA 外的函数、附加选择器/比较均为“非空 + 其他判断”。
        expressions = ' '.join(str(content.get(key) or '') for key in ('conditionExpStr', 'resultExpStr'))
        has_other_logic = bool(other_functions) or any(symbol in expressions for symbol in (' == ', ' != ', ' > ', ' < ', '&&', '||'))

        if len(operands) == 1 and not has_other_logic:
            category = '纯非空'
        elif is_multi:
            category = '多数据点非空'
        elif has_other_logic:
            category = '非空 + 其他判断'
        else:
            category = '单数据点非空'
        primary[category] += 1
        add_example(examples, category, row)
        if len(operands) == 1:
            tags['单数据点'] += 1
        if len(operands) >= 2:
            tags['多个 NOT_NA 数据点'] += 1
        if is_repeat:
            tags['可重复字段组路径'] += 1
        if is_cross:
            tags['跨访视或跨表单路径'] += 1
        if has_other_logic:
            tags['非空与其他函数/比较组合'] += 1

    percent = lambda count: round(count * 100 / total, 2) if total else 0
    return {
        'source_file': source.name,
        'total_not_na_rules': total,
        'definition': {
            '纯非空': '仅一个 NOT_NA 操作数，且无其他函数、比较或逻辑连接。',
            '单数据点非空': '仅一个 NOT_NA 操作数，且不属于“非空 + 其他判断”。',
            '多数据点非空': '两个及以上 NOT_NA 操作数，或 NOT_NA 操作数位于可重复字段组/跨访视或跨表单路径。',
            '非空 + 其他判断': 'NOT_NA 与时间、范围、枚举、等值、不等值或 AND/OR 等表达式共同出现。',
        },
        'primary_categories': {key: {'count': value, 'percent': percent(value)} for key, value in primary.items()},
        'structural_tags': {key: {'count': value, 'percent': percent(value)} for key, value in tags.items()},
        'examples': dict(examples),
        'path_marker_note': '原始 09完整规则.json 中未检出“※”字符；本报告以 selector 节点的 repeatability、访视节点和表单节点判定路径结构。',
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = analyze(args.source)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'total': report['total_not_na_rules'], 'categories': report['primary_categories'], 'tags': report['structural_tags']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
