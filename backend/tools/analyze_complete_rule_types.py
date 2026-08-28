"""统计完整 RDMP 规则 JSON 的结构类型，并映射到当前生成器的能力边界。"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from sample_complete_rules import iter_json_array


CURRENT_GENERATOR_CAPABILITIES = {
    'REQUIRED': '仅生成 isNA(目标字段) 的必填核查',
    'CONDITIONAL_REQUIRED': '生成显式路径、NOT_NA、INCLUDE/NOT_INCLUDE、AND 及子句内多值 OR 条件 + isNA(目标字段)',
    'LAB': '仅生成 lbIsNormal / notLbIsNormal 实验室核查',
    'COMPARISON': '生成日期先后、同日时间先后、日期+时间组合先后、dateApart、数值阈值/范围外、数值差值不等于及包含关系核查',
    'MEMBERSHIP': '生成字段包含/不包含指定值（INCLUDE / NOT_INCLUDE），并尝试映射 CodeList 编码',
    'CUSTOM': '仅生成占位表达式，需人工完善',
}


def decode_content(row):
    content = row.get('content') or row.get('ruleContent') or {}
    for _ in range(2):
        if not isinstance(content, str):
            break
        try:
            content = json.loads(content)
        except json.JSONDecodeError:
            return {}
    return content if isinstance(content, dict) else {}


def functions_in(value, result):
    if isinstance(value, dict):
        if value.get('type') == 'FUNCTION':
            result.append(str(value.get('subType') or value.get('expCode') or 'UNKNOWN_FUNCTION'))
        for child in value.values():
            functions_in(child, result)
    elif isinstance(value, list):
        for child in value:
            functions_in(child, result)


def selectors_in(value, result):
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            result.append(value)
        for child in value.values():
            selectors_in(child, result)
    elif isinstance(value, list):
        for child in value:
            selectors_in(child, result)


def add_example(bucket, key, rule_id):
    examples = bucket[key]
    if len(examples) < 5:
        examples.append(rule_id)


def classify_support(functions, content):
    scene = str(content.get('scene') or '')
    if scene and scene != 'LOGIC_CHECK':
        return f'未自动实现：{scene} 场景'
    func_set = set(functions)
    if not func_set:
        return '无结果函数/非逻辑核查结构'
    if func_set <= {'IS_NA'}:
        return 'DVP 明确模板可生成：条件必填' if content.get('conditionExpStr') else 'DVP 明确模板可生成：必填核查'
    if func_set <= {'LB_IS_NORMAL', 'NOT_LB_IS_NORMAL'}:
        return 'DVP 明确模板可生成：实验室核查'
    if func_set <= {'TIME_DIFF'}:
        return 'DVP 明确模板可生成：字段早于/晚于比较'
    if func_set <= {'TIME_DIFF_WITHIN_A_DAY'}:
        return 'DVP 明确模板可生成：同日时间先后比较'
    if func_set <= {'TO_TIME_STAMP'}:
        return 'DVP 明确模板可生成：日期+时间组合先后比较'
    if func_set <= {'TO_NUMBER'}:
        return 'DVP 明确模板可生成：数值差值不等于比较'
    if func_set <= {'DATE_APART'}:
        return 'DVP 明确模板可生成：日期间隔比较'
    if func_set <= {'NOT_IN_RANGE'}:
        return 'DVP 明确模板可生成：数值范围外核查'
    if func_set <= {'INCLUDE', 'NOT_INCLUDE'}:
        return 'DVP 明确模板可生成：字段包含/不包含核查'
    return '未自动实现：需新增表达式构建器或人工完善'


def analyze(source: Path):
    total = 0
    projects = set()
    scene_counts = Counter()
    content_scene_counts = Counter()
    function_counts = Counter()
    condition_function_counts = Counter()
    support_counts = Counter()
    construct_counts = Counter()
    function_examples = defaultdict(list)
    unsupported_function_examples = defaultdict(list)
    support_examples = defaultdict(list)

    for row in iter_json_array(source):
        total += 1
        rule_id = str(row.get('id') or row.get('ruleId') or '')
        projects.add(str(row.get('project_id') or row.get('projectId') or ''))
        raw_scene = row.get('scene') if row.get('scene') is not None else row.get('ruleScene')
        scene_counts[str(raw_scene) if raw_scene not in (None, '') else 'UNKNOWN'] += 1
        content = decode_content(row)
        if not content:
            construct_counts['无可解析 content'] += 1
            continue

        content_scene_counts[str(content.get('scene') or 'UNKNOWN')] += 1
        functions = []
        functions_in(content.get('resultExp'), functions)
        condition_functions = []
        functions_in(content.get('conditionExp'), condition_functions)
        for function in set(functions):
            function_counts[function] += 1
            add_example(function_examples, function, rule_id)
        for function in set(condition_functions):
            condition_function_counts[function] += 1

        selectors = []
        for key in ('conditionExp', 'resultExp', 'queryExp'):
            selectors_in(content.get(key), selectors)
        target = content.get('targetObj') or {}
        target_selector = target.get('selector') if isinstance(target, dict) else None
        target_nodes = target_selector.get('list') if isinstance(target_selector, dict) else []
        if target_nodes:
            construct_counts['具备目标字段路径'] += 1
            if any(bool(node.get('repeatability')) for node in target_nodes if isinstance(node, dict)):
                construct_counts['目标包含可重复组'] += 1
        if content.get('conditionExp') or content.get('conditionExpStr'):
            construct_counts['含条件表达式'] += 1
        if content.get('iff') is True:
            construct_counts['iff=true'] += 1
        if row.get('is_dynamic_visit') in (1, '1', True):
            construct_counts['动态访视规则'] += 1
        if len(selectors) > 1:
            construct_counts['多字段/跨对象选择器'] += 1

        support = classify_support(functions, content)
        support_counts[support] += 1
        add_example(support_examples, support, rule_id)
        for function in set(functions) - {
            'IS_NA', 'LB_IS_NORMAL', 'NOT_LB_IS_NORMAL', 'TIME_DIFF', 'TIME_DIFF_WITHIN_A_DAY',
            'TO_TIME_STAMP', 'TO_NUMBER', 'DATE_APART', 'NOT_IN_RANGE', 'INCLUDE', 'NOT_INCLUDE',
        }:
            add_example(unsupported_function_examples, function, rule_id)

    return {
        'source_file': source.name,
        'total_rule_count': total,
        'project_count': len(projects - {''}),
        'current_generator_capabilities': CURRENT_GENERATOR_CAPABILITIES,
        'classification': {
            'rule_scene_counts': dict(scene_counts),
            'content_scene_counts': dict(content_scene_counts),
            'result_function_rule_counts': dict(function_counts.most_common()),
            'condition_function_rule_counts': dict(condition_function_counts.most_common()),
            'structural_construct_counts': dict(construct_counts.most_common()),
            'generator_support_counts': dict(support_counts.most_common()),
            'function_examples': dict(function_examples),
            'unsupported_function_examples': dict(unsupported_function_examples),
            'support_examples': dict(support_examples),
        },
        'interpretation': {
            'automatic_supported_functions': [
                'IS_NA（无条件、单字段多值等值条件）',
                'LB_IS_NORMAL、NOT_LB_IS_NORMAL',
                'TIME_DIFF（明确字段早于/晚于模板）',
                'TIME_DIFF_WITHIN_A_DAY（明确“同日/当天早于或晚于”模板）',
                'TO_TIME_STAMP（明确“[日期]+[时间]早于/晚于[日期]+[时间]”模板）',
                'TO_NUMBER（明确“[目标]不等于[字段A]-[字段B]”模板）',
                'DATE_APART（明确“前者较后者间隔天数”模板）',
                'NOT_IN_RANGE（明确数值范围外模板）',
                'INCLUDE、NOT_INCLUDE（明确字段包含/不包含模板）',
            ],
            'not_automatically_implemented': [
                '除上述模板外的 RDMP 函数（例如 NOT_TIME_SERIAL、IN_RANGE、GET_SITE_CODE、聚合等，以实际统计为准）',
                '任意 conditionExp 的还原；当前支持明确 AND、子句内多值 OR、NOT_NA、INCLUDE/NOT_INCLUDE 条件，不支持任意嵌套或跨子句 OR',
                '动态访视、衍生、表内激活等非逻辑核查场景的创建结构',
            ],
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
        'total_rule_count': report['total_rule_count'],
        'project_count': report['project_count'],
        'function_types': len(report['classification']['result_function_rule_counts']),
        'support_counts': report['classification']['generator_support_counts'],
        'output_file': str(args.output),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
