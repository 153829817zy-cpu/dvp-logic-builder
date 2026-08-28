"""按真实 JSON 结构细分表内激活与动态激活规则。"""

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


def selectors(value):
    result = []
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            result.append(value)
        for child in value.values():
            result.extend(selectors(child))
    elif isinstance(value, list):
        for child in value:
            result.extend(selectors(child))
    return result


def symbols(value):
    result = []
    if isinstance(value, dict):
        if value.get('type') == 'SYMBOL':
            result.append(str(value.get('subType') or ''))
        for child in value.values():
            result.extend(symbols(child))
    elif isinstance(value, list):
        for child in value:
            result.extend(symbols(child))
    return result


def target_kind(targets):
    kinds = []
    repeated = False
    for target in targets:
        obj = target.get('selectObj') or {}
        nodes = (obj.get('selector') or {}).get('list') or []
        if nodes:
            kinds.append(str(nodes[-1].get('nodeType') or 'UNKNOWN'))
            repeated = repeated or any(bool(node.get('repeatability')) for node in nodes if isinstance(node, dict))
    label = {'2': '访视', '3': '表单', '4': '字段组', '6': '字段'}
    return '+'.join(sorted({label.get(kind, f'节点{kind}') for kind in kinds})) or '无目标路径', repeated


def condition_kind(content):
    expr = content.get('conditionExp')
    refs = selectors(expr)
    ops = set(symbols(expr))
    if not expr:
        return '无条件', False
    if not refs:
        return '内部变量原文条件（不可重绑定）', False
    parts = []
    if 'OR' in ops:
        parts.append('含 OR')
    if 'AND' in ops:
        parts.append('含 AND')
    if 'EQUAL' in ops:
        parts.append('等值')
    if not parts:
        parts.append('结构化其他条件')
    return ' + '.join(parts), True


def capability(scene, target_count, kind, cond, path_bound):
    if not path_bound:
        return '待实现：内部变量原文条件需映射'
    if scene == 'INTABLE_ACTIVATION' and target_count != 1:
        return '待实现：多目标表内激活'
    if scene == 'DYNAMIC_ACTIVATION' and target_count != 1:
        return '待实现：多目标动态激活'
    if scene == 'DYNAMIC_ACTIVATION' and kind != '表单':
        return '待实现：非表单动态目标'
    if '含 OR' in cond:
        return '已支持：结构化 OR/AND 条件（需字段路径）'
    if '等值' in cond:
        return '已支持：结构化等值条件'
    return '待实现：结构化特殊条件'


def analyze(source: Path):
    rows = {'INTABLE_ACTIVATION': [], 'DYNAMIC_ACTIVATION': []}
    for row in iter_json_array(source):
        content = decode(row.get('content') or row.get('ruleContent'))
        scene = content.get('scene')
        if scene in rows:
            rows[scene].append((row, content))

    result = {'source_file': source.name, 'scenes': {}}
    for scene, entries in rows.items():
        target_counts, target_kinds, conditions, repeatability, capabilities = (Counter() for _ in range(5))
        combinations, examples = Counter(), defaultdict(list)
        for row, content in entries:
            targets = content.get('targetObjs') or []
            kind, repeated = target_kind(targets)
            cond, bound = condition_kind(content)
            cap = capability(scene, len(targets), kind, cond, bound)
            target_counts[f'{len(targets)} 个目标'] += 1
            target_kinds[kind] += 1
            conditions[cond] += 1
            repeatability['目标含可重复节点' if repeated else '目标不含可重复节点'] += 1
            capabilities[cap] += 1
            combo = f'{len(targets)}目标 × {kind} × {cond}'
            combinations[combo] += 1
            if len(examples[cap]) < 3:
                examples[cap].append({'id': row.get('id'), 'desc': row.get('desc'), 'topology': combo})
        result['scenes'][scene] = {
            'total': len(entries),
            'target_count_distribution': dict(target_counts.most_common()),
            'target_kind_distribution': dict(target_kinds.most_common()),
            'condition_style_distribution': dict(conditions.most_common()),
            'repeatability_distribution': dict(repeatability.most_common()),
            'forward_build_capability': dict(capabilities.most_common()),
            'topology_combinations_top_20': dict(combinations.most_common(20)),
            'examples_by_capability': dict(examples),
        }
    result['notes'] = [
        '“已支持”仅表示已有 DVP 标准写法可构建并做 grammarCheck，不代表可直接重建所有来源 JSON。',
        '内部变量原文条件例如 PEPERF=1 缺少字段 selector，必须建立变量映射，不能根据名称猜测。',
        '统计分类互斥维度分别为目标数量、目标层级、条件写法；不同维度的数字不能相加。',
    ]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = analyze(args.source)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value['total'] for key, value in report['scenes'].items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
