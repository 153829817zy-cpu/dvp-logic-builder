"""分析完整规则库中 NOT_NA（非空）函数的结构与实现缺口。"""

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


def functions_in(value, out):
    if isinstance(value, dict):
        if value.get('type') == 'FUNCTION':
            out.append(str(value.get('subType') or value.get('expCode') or 'UNKNOWN'))
        for child in value.values():
            functions_in(child, out)
    elif isinstance(value, list):
        for child in value:
            functions_in(child, out)


def selector_stats(value):
    selectors = []
    def visit(node):
        if isinstance(node, dict):
            if node.get('type') == 'SELECTOR':
                selectors.append(node)
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    repeated = False
    for selector in selectors:
        nodes = ((selector.get('selector') or {}).get('list') or [])
        repeated = repeated or any(bool(item.get('repeatability')) for item in nodes if isinstance(item, dict))
    return len(selectors), repeated


def add_example(bucket, key, row, content):
    if len(bucket[key]) >= 5:
        return
    bucket[key].append({
        'id': row.get('id'),
        'oid': row.get('oid'),
        'project_id': row.get('project_id'),
        'desc': row.get('desc'),
        'condition_expression': content.get('conditionExpStr'),
        'result_expression': content.get('resultExpStr'),
        'iff': content.get('iff'),
    })


def analyze(source):
    location_counts = Counter()
    signature_counts = Counter()
    examples = defaultdict(list)
    scene_counts = Counter()

    for row in iter_json_array(source):
        content = decode(row.get('content') or row.get('ruleContent'))
        if not content:
            continue
        condition_functions, result_functions = [], []
        functions_in(content.get('conditionExp'), condition_functions)
        functions_in(content.get('resultExp'), result_functions)
        in_condition = 'NOT_NA' in condition_functions
        in_result = 'NOT_NA' in result_functions
        if not in_condition and not in_result:
            continue

        scene = str(content.get('scene') or 'UNKNOWN')
        scene_counts[scene] += 1
        if in_condition:
            location_counts['NOT_NA 作为条件函数'] += 1
        if in_result:
            location_counts['NOT_NA 作为结果函数'] += 1
        condition_selectors, condition_repeating = selector_stats(content.get('conditionExp'))
        result_selectors, result_repeating = selector_stats(content.get('resultExp'))
        signature = (
            scene,
            '条件' if in_condition else '',
            '结果' if in_result else '',
            tuple(sorted(set(condition_functions))),
            tuple(sorted(set(result_functions))),
            bool(content.get('iff')),
            condition_selectors,
            result_selectors,
            condition_repeating or result_repeating,
        )
        signature_counts[signature] += 1
        add_example(examples, signature, row, content)

    signatures = []
    for signature, count in signature_counts.most_common():
        scene, condition_location, result_location, condition_funcs, result_funcs, iff, condition_selectors, result_selectors, repeating = signature
        signatures.append({
            'count': count,
            'scene': scene,
            'not_na_location': '、'.join(v for v in (condition_location, result_location) if v),
            'condition_functions': list(condition_funcs),
            'result_functions': list(result_funcs),
            'iff': iff,
            'condition_selector_count': condition_selectors,
            'result_selector_count': result_selectors,
            'has_repeating_group': repeating,
            'examples': examples[signature],
        })
    return {
        'source_file': source.name,
        'summary': dict(location_counts),
        'scene_counts': dict(scene_counts),
        'structural_signatures': signatures,
        'current_code_gap': {
            'result_not_na': '当前 rule_generator 未生成 NOT_NA(目标字段)；仅生成 isNA(目标字段)。',
            'condition_not_na': '当前仅能从 DVP 文本组装“字段 = 值”条件，不能将 NOT_NA(字段) 作为前置条件或与其他条件组合。',
            'selectors': '当前生成结果的 targetObj.path 仍是人工配置占位，不能复刻这些规则的选择器、重复组和上下文变量。',
            'iff': '当前条件必填固定 condition_iff=False；不能保留源规则 iff=true 的触发语义。',
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = analyze(args.source)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'summary': report['summary'],
        'signature_count': len(report['structural_signatures']),
        'output': str(args.output),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
