"""将 DVP 中与当前项目已发布规则完全一致的复杂条目安全复用为重绑定草案。"""

from __future__ import annotations

import json
import copy
import re
from pathlib import Path
from typing import Any

from services.rule_ast_compiler import is_rebindable_logic_check
from services.rule_ast import build_rule_ast, selector_reference
from services.rule_selector_hints import normalize_rule_text


_RATIO_QUERY = re.compile(
    r'^\s*\[([^\]]+)\]\s*(?:与|和)\s*([^/\[\]，,]+?)\s*/\s*([^\[\]，,]+?)\s*结果不一致',
)
_SUM_QUERY = re.compile(r'^\s*\[([^\]]+)\]\s*(?:与|和)\s*计算结果不一致')
# 仅列出医学量表中“同一字段组、同一算法、前一小计紧邻后一小计”的明确成对边界。
# 不能以“总分”字样本身推断分段；例如“本期总分”前出现“上期总分”仍须人工确认。
_COMPLEMENTARY_TOTAL_PAIRS = frozenset({('上肢总分', '下肢总分')})


def apply_verified_rule_rebinds(parsed_checks: list[dict], project: dict | None) -> list[dict]:
    """用当前项目缓存的原始 AST 补齐 *完全* 匹配的人工条目。

    规则编号存在时，编号和质疑文案必须同时一致；编号缺失时，文案在当前快照中
    必须唯一。缓存 selector 的 UID 不会被复用，推送时仍会在当前快照重新解析。
    """
    if not project:
        return parsed_checks
    project_path = Path(str(project.get('local_path') or ''))
    parsed_path = project_path / 'rdmp' / 'rule_details_parsed.json'
    raw_path = project_path / 'rdmp' / 'rule_details.json'
    if not parsed_path.exists() or not raw_path.exists():
        return parsed_checks
    try:
        parsed_rows = json.loads(parsed_path.read_text(encoding='utf-8'))
        raw_rows = json.loads(raw_path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return parsed_checks
    if not isinstance(parsed_rows, list) or not isinstance(raw_rows, list):
        return parsed_checks

    by_oid: dict[str, dict] = {}
    by_query: dict[str, list[dict]] = {}
    for raw, parsed in zip(raw_rows, parsed_rows):
        if not isinstance(raw, dict) or not isinstance(parsed, dict):
            continue
        raw_query = str(raw.get('desc') or raw.get('name') or '').strip()
        parsed_query = str(parsed.get('query_text') or '').strip()
        # 解析文件与原始详情文件由同一次同步按顺序生成。缓存若被部分覆盖或
        # 损坏，二者文案不一致时绝不能把相邻规则的 AST 误配给当前规则。
        if raw_query and parsed_query and normalize_rule_text(raw_query) != normalize_rule_text(parsed_query):
            continue
        ast = parsed.get('ast') or {}
        if not is_rebindable_logic_check(ast):
            continue
        oid = str(raw.get('oid') or raw.get('ruleOid') or '').strip()
        query = parsed_query or raw_query
        key = normalize_rule_text(query)
        if not key:
            continue
        candidate = {'oid': oid, 'query_text': query, 'ast': ast}
        if oid:
            by_oid[oid] = candidate
        by_query.setdefault(key, []).append(candidate)

    candidates = [candidate for values in by_query.values() for candidate in values]
    for check in parsed_checks:
        if not check.get('needs_manual'):
            continue
        row = check.get('dvp_row') or {}
        query = str(row.get('query_desc') or '').strip()
        key = normalize_rule_text(query)
        if not key:
            continue
        source_oid = str(row.get('source_check_id') or row.get('check_id') or '').strip()
        candidate = by_oid.get(source_oid) if source_oid else None
        if candidate and normalize_rule_text(candidate['query_text']) != key:
            continue
        if not candidate:
            matches = by_query.get(key) or []
            candidate = matches[0] if len(matches) == 1 else None
        if not candidate:
            candidate = _find_verified_ratio_structure_rebind(
                query, row, candidates, project_path,
            )
        if not candidate:
            candidate = _find_verified_contiguous_sum_structure_rebind(
                query, row, candidates, project_path,
            )
        if candidate:
            _mark_verified_rebind(check, candidate)
    return parsed_checks


def _mark_verified_rebind(check: dict, candidate: dict) -> None:
    target = (candidate['ast'].get('target') or {}).get('field') or {}
    mode = str(candidate.get('mode') or 'EXACT')
    check.update({
        'check_type': 'VERIFIED_REBIND',
        'check_type_label': '已验证结构重绑定' if mode == 'STRUCTURAL' else '已验证规则重绑定',
        'target_field': str(target.get('name') or check.get('target_field') or ''),
        'needs_manual': False,
        'manual_reason': '',
        'confidence': 'high',
        'verified_rule_ast': candidate['ast'],
        'verified_source_rule_oid': candidate['oid'],
        'verified_rebind_mode': mode,
    })


def _ratio_parts(query: str) -> tuple[str, str, str] | None:
    match = _RATIO_QUERY.search(str(query or ''))
    if not match:
        return None
    parts = tuple(part.strip() for part in match.groups())
    return parts if all(parts) else None


def _sum_target_name(query: str) -> str:
    match = _SUM_QUERY.search(str(query or ''))
    return str(match.group(1) or '').strip() if match else ''


def _find_verified_ratio_structure_rebind(
    query: str, row: dict, candidates: list[dict], project_path: Path,
) -> dict | None:
    """以已发布的除法 AST 重绑定 DVP 明确写出的同表单相邻三字段结构。

    仅允许“分母、分子、目标”在当前同一字段组的排序中连续出现，例如
    ``第二组：总试次数 → 成功试次数 → 成功率``。这既给出分子/分母/目标的
    唯一对应，也避免把重复出现的“成功率”“成功试次数”按名称猜测匹配。
    """
    target_name, numerator_name, denominator_name = _ratio_parts(query) or ('', '', '')
    form_name = str(row.get('form_name') or '').strip()
    if not target_name or not form_name:
        return None
    target_triplet = _ordered_ratio_triplet(
        project_path, form_name, denominator_name, numerator_name, target_name,
    )
    if not target_triplet:
        return None
    denominator, numerator, target = target_triplet
    for candidate in candidates:
        source_parts = _ratio_parts(candidate.get('query_text') or '')
        ast = candidate.get('ast') or {}
        if not source_parts or not is_rebindable_logic_check(ast):
            continue
        source_target_name, source_numerator_name, source_denominator_name = source_parts
        if source_target_name != target_name or source_numerator_name != numerator_name:
            continue
        references = _ast_field_references(ast)
        source_target = (ast.get('target') or {}).get('field') or {}
        source_target_oid = str(source_target.get('oid') or '')
        source_numerator = _unique_reference(references, source_numerator_name)
        source_denominator = _unique_reference(references, source_denominator_name)
        if not source_target_oid or not source_numerator or not source_denominator:
            continue
        replacement = {
            source_target_oid: target,
            str(source_numerator.get('oid') or ''): numerator,
            str(source_denominator.get('oid') or ''): denominator,
        }
        if len(replacement) != 3 or not all(replacement):
            continue
        rebound_ast = _replace_ast_field_references(ast, replacement)
        rebound_ast['query_text'] = query
        return {
            'oid': candidate.get('oid') or '',
            'query_text': query,
            'ast': rebound_ast,
            'mode': 'STRUCTURAL',
        }
    return None


def _ordered_ratio_triplet(
    project_path: Path, form_name: str, denominator_name: str,
    numerator_name: str, target_name: str,
) -> tuple[dict, dict, dict] | None:
    forms_path = project_path / 'rdmp' / 'forms.json'
    try:
        forms = json.loads(forms_path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return None
    for form in forms if isinstance(forms, list) else []:
        if not isinstance(form, dict) or str(form.get('formName') or '').strip() != form_name:
            continue
        for group in _field_groups((form.get('struct') or {})):
            fields = sorted(group, key=lambda field: int(field.get('orderSort') or 0))
            for index, field in enumerate(fields[:-2]):
                following = fields[index + 1:index + 3]
                if (
                    str(field.get('standardName') or '').strip() == denominator_name
                    and str(following[0].get('standardName') or '').strip() == numerator_name
                    and str(following[1].get('standardName') or '').strip() == target_name
                    and all(str(item.get('oid') or '').strip() for item in (field, *following))
                ):
                    return field, following[0], following[1]
    return None


def _field_groups(value: Any) -> list[list[dict]]:
    groups: list[list[dict]] = []
    if not isinstance(value, dict):
        return groups
    children = value.get('children') or []
    fields = [child for child in children if isinstance(child, dict) and child.get('flag') == 'I']
    if fields:
        groups.append(fields)
    for child in children:
        groups.extend(_field_groups(child))
    return groups


def _find_verified_contiguous_sum_structure_rebind(
    query: str, row: dict, candidates: list[dict], project_path: Path,
) -> dict | None:
    """重绑定已发布“连续评分项求和”逻辑，拒绝聚合/歧义总分。"""
    target_name = _sum_target_name(query)
    form_name = str(row.get('form_name') or '').strip()
    if not target_name or not form_name:
        return None
    target_and_items = _preceding_score_items(project_path, form_name, target_name)
    if not target_and_items:
        return None
    target, current_items = target_and_items
    for candidate in candidates:
        source_ast = candidate.get('ast') or {}
        source_target_name = _sum_target_name(candidate.get('query_text') or '')
        source_target = (source_ast.get('target') or {}).get('field') or {}
        if (
            not source_target_name or source_target_name == target_name
            or not is_rebindable_logic_check(source_ast)
            or str(source_target.get('name') or '').strip() != source_target_name
        ):
            continue
        source_items = _sum_operand_references(source_ast)
        source_form = ((source_ast.get('target') or {}).get('form') or {}).get('name') or ''
        if str(source_form).strip() != form_name or not source_items:
            continue
        source_target_oid = str(source_target.get('oid') or '')
        if not source_target_oid:
            continue
        if len(source_items) != len(current_items):
            synthesized = _synthesize_contiguous_sum_ast(
                source_ast, current_items, target, query,
            )
            if not synthesized:
                continue
            return {
                'oid': candidate.get('oid') or '',
                'query_text': query,
                'ast': synthesized,
                'mode': 'STRUCTURAL',
            }
        replacement = {
            source_target_oid: target,
            **{
                str(source_item.get('oid') or ''): current_item
                for source_item, current_item in zip(source_items, current_items)
            },
        }
        if len(replacement) != len(current_items) + 1 or not all(replacement):
            continue
        rebound_ast = _replace_ast_field_references(source_ast, replacement)
        rebound_ast['query_text'] = query
        return {
            'oid': candidate.get('oid') or '',
            'query_text': query,
            'ast': rebound_ast,
            'mode': 'STRUCTURAL',
        }
    return None


def _preceding_score_items(
    project_path: Path, form_name: str, target_name: str,
) -> tuple[dict, list[dict]] | None:
    """返回总分字段及其前方同一分段的连续数据项。

    固定文本、空 OID、非 ITEM 节点都会切断评分项区间。目标名称本身必须在表单
    中唯一，避免“轻触觉总分”这类同名聚合字段被自动套入逐项加和模板。
    """
    forms_path = project_path / 'rdmp' / 'forms.json'
    try:
        forms = json.loads(forms_path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return None
    matched: list[tuple[dict, list[dict]]] = []
    for form in forms if isinstance(forms, list) else []:
        if not isinstance(form, dict) or str(form.get('formName') or '').strip() != form_name:
            continue
        for group in _all_child_groups(form.get('struct') or {}):
            ordered = sorted(group, key=lambda field: int(field.get('orderSort') or 0))
            for index, field in enumerate(ordered):
                if (
                    field.get('flag') != 'I'
                    or str(field.get('standardName') or '').strip() != target_name
                    or not str(field.get('oid') or '').strip()
                ):
                    continue
                preceding: list[dict] = []
                total_boundary_is_confirmed = False
                invalid_total_boundary = False
                for item in reversed(ordered[:index]):
                    if item.get('flag') != 'I' or not str(item.get('oid') or '').strip():
                        break
                    item_name = str(item.get('standardName') or '').strip()
                    if '总分' in item_name:
                        if (item_name, target_name) in _COMPLEMENTARY_TOTAL_PAIRS:
                            total_boundary_is_confirmed = True
                        else:
                            invalid_total_boundary = True
                        break
                    preceding.append(item)
                preceding.reverse()
                if 2 <= len(preceding) <= 30 and all(
                    str(item.get('type') or '') in {'selectSummary', 'inputSummary'}
                    for item in preceding
                ) and not invalid_total_boundary and (
                    not total_boundary_is_confirmed
                    or (len(preceding) == 2 and target_name == '下肢总分')
                ):
                    matched.append((field, preceding))
    return matched[0] if len(matched) == 1 else None


def _all_child_groups(value: Any) -> list[list[dict]]:
    groups: list[list[dict]] = []
    if not isinstance(value, dict):
        return groups
    children = [child for child in (value.get('children') or []) if isinstance(child, dict)]
    if children:
        groups.append(children)
    for child in children:
        groups.extend(_all_child_groups(child))
    return groups


def _sum_operand_references(ast: dict) -> list[dict]:
    """读取加和结果表达式的项，且验证 token 恰为已发布的数值加和结构。"""
    expression = (ast.get('assertion') or {}).get('expression')
    if not isinstance(expression, list):
        return []
    functions = set((ast.get('assertion') or {}).get('functions') or [])
    if functions != {'TO_NUMBER'}:
        return []
    subtypes = [str(token.get('subType') or '') for token in expression if isinstance(token, dict)]
    if 'NOT_EQUAL' not in subtypes or subtypes.count('PLUS') < 1:
        return []
    target_oid = str(((ast.get('target') or {}).get('field') or {}).get('oid') or '')
    refs = _ast_field_references({'condition': {}, 'assertion': {'expression': expression}})
    unique: list[dict] = []
    seen: set[str] = set()
    for reference in refs:
        oid = str(reference.get('oid') or '')
        if not oid or oid == target_oid or oid in seen:
            continue
        seen.add(oid)
        unique.append(reference)
    return unique if len(unique) == subtypes.count('PLUS') + 1 else []


def _synthesize_contiguous_sum_ast(
    source_ast: dict, items: list[dict], target: dict, query: str,
) -> dict | None:
    """按已验证数值加和 token 结构生成不同项数的同组总分 AST。

    只合成 selector 容器和重复的 `toNumber/PLUS/notNA` token；函数、符号和
    语义均来自同一项目已发布的连续评分项加和规则。所有 selector 在推送前仍会
    被当前快照重新解析，合成时不保留来源 UID/contextKey。
    """
    base = _first_assertion_selector(source_ast)
    if not base:
        return None
    item_selectors = [_synthetic_field_selector(base, item) for item in items]
    target_selector = _synthetic_field_selector(base, target)
    condition: list[dict] = []
    for index, selector in enumerate(item_selectors):
        if index:
            condition.extend([
                {'type': 'INPUT', 'content': ' '},
                {'type': 'SYMBOL', 'subType': 'AND', 'code': '&&'},
                {'type': 'INPUT', 'content': ' '},
            ])
        condition.extend([
            {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, selector,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
        ])
    result: list[dict] = []
    for index, selector in enumerate(item_selectors):
        if index:
            result.extend([
                {'type': 'INPUT', 'content': ' '},
                {'type': 'SYMBOL', 'subType': 'PLUS', 'code': '+'},
                {'type': 'INPUT', 'content': ' '},
            ])
        result.extend([
            {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, selector,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
        ])
    result.extend([
        {'type': 'INPUT', 'content': ' '},
        {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='},
        {'type': 'INPUT', 'content': ' '}, target_selector,
    ])
    return build_rule_ast({
        'scene': 'LOGIC_CHECK', 'targetObj': target_selector, 'triggerQuery': True,
        'iff': False, 'conditionExp': condition, 'resultExp': result,
    }, query_text=query)


def _first_assertion_selector(ast: dict) -> dict | None:
    for token in (ast.get('assertion') or {}).get('expression') or []:
        if isinstance(token, dict) and token.get('type') == 'SELECTOR':
            return token
    return None


def _synthetic_field_selector(base: dict, field: dict) -> dict:
    selector = copy.deepcopy(base)
    oid = str(field.get('oid') or '').strip()
    name = str(field.get('standardName') or '').strip()
    nodes = ((selector.get('selector') or {}).get('list') or [])
    if not nodes or not oid or not name:
        raise ValueError('连续评分项缺少可绑定字段 OID 或名称')
    last = nodes[-1]
    last['oid'] = oid
    last['uid'] = f'verified-structure-{oid}'
    last['cnName'] = name
    selector['contextKey'] = f'verified-structure-{oid}'
    selector['path'] = f'verified-structure/{oid}'
    return selector


def _ast_field_references(ast: dict) -> list[dict]:
    references: list[dict] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if value.get('type') == 'SELECTOR':
                references.append(selector_reference(value).get('field') or {})
                return
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk((ast.get('condition') or {}).get('expression'))
    walk((ast.get('assertion') or {}).get('expression'))
    return references


def _unique_reference(references: list[dict], name: str) -> dict | None:
    matches = [reference for reference in references if str(reference.get('name') or '').strip() == name]
    oids = {str(reference.get('oid') or '').strip() for reference in matches}
    return matches[0] if len(oids) == 1 and next(iter(oids), '') else None


def _replace_ast_field_references(ast: dict, replacement: dict[str, dict]) -> dict:
    """只替换 AST 的字段名称/OID；来源 UID 作为绑定键保留，绝不进入输出。"""
    rebound = copy.deepcopy(ast)

    def replace_reference(reference: dict) -> None:
        field = reference.get('field') or {}
        replacement_field = replacement.get(str(field.get('oid') or ''))
        if replacement_field:
            field['oid'] = str(replacement_field['oid'])
            field['name'] = str(replacement_field['standardName'])
        for node in reference.get('nodes') or []:
            if not isinstance(node, dict) or node.get('node_type') != 6:
                continue
            replacement_field = replacement.get(str(node.get('oid') or ''))
            if replacement_field:
                node['oid'] = str(replacement_field['oid'])
                node['name'] = str(replacement_field['standardName'])

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if value.get('type') == 'SELECTOR':
                nodes = ((value.get('selector') or {}).get('list') or [])
                if nodes and isinstance(nodes[-1], dict):
                    replacement_field = replacement.get(str(nodes[-1].get('oid') or ''))
                    if replacement_field:
                        nodes[-1]['oid'] = str(replacement_field['oid'])
                        nodes[-1]['cnName'] = str(replacement_field['standardName'])
                return
            if 'field' in value and 'nodes' in value:
                replace_reference(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(rebound)
    return rebound
