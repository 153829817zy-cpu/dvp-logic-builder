"""把来源规则 AST 安全重绑定为当前项目的 RDMP 表达式节点。"""

import copy
import re
from typing import Any

from services.expression_builder import (
    build_activation_detail,
    build_and_expression,
    build_logic_check_detail,
    build_not_na_expression,
    build_query_expression,
)
from services.rule_ast import selector_reference


TIME_DATE_FUNCTIONS = {
    'TIME_DIFF',
    'DATE_APART',
    'TIME_DIFF_WITHIN_A_DAY',
    'NOT_TIME_SERIAL',
}
SAFE_CONDITION_FUNCTIONS = TIME_DATE_FUNCTIONS | {'NOT_NA'}

GENERAL_EXPRESSION_FUNCTIONS = {
    # 比较与空值
    'EQUAL', 'NOT_EQUAL', 'IS_NA', 'NOT_NA',
    # 数值与衍生计算（完整规则 JSON 中以 token 表达；此处不执行计算）
    'PLUS', 'MINUS', 'MULTIPLY', 'DIVISION', 'FLOOR', 'BMI', 'GET_SCORE',
    'CALCULATE_TOTAL_SCORE',
    # 转换、范围、包含与站点函数
    'TO_TIME_STAMP',
    'TO_NUMBER',
    'IN_RANGE',
    'NOT_IN_RANGE',
    'INCLUDE',
    'NOT_INCLUDE',
    'GET_SITE_CODE',
}

# 这些函数均来自完整规则 JSON。逆向构建不重写其语义，只原样保留 token 并
# 重绑定 SELECTOR；未知函数仍明确拒绝，避免把未验证写法带入目标项目。
REBINDABLE_RESULT_FUNCTIONS = TIME_DATE_FUNCTIONS | GENERAL_EXPRESSION_FUNCTIONS
REBINDABLE_CONDITION_FUNCTIONS = REBINDABLE_RESULT_FUNCTIONS

_NUMBER_LITERAL = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$')
_DATE_LITERAL = re.compile(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$')
_RAW_IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
_RAW_EXPRESSION_OPERATOR = re.compile(r'(?:==|!=|>=|<=|&&|\|\||[=<>])')


def unbound_reference_inputs(expression: Any) -> list[str]:
    """找出没有 SELECTOR 的原文变量表达式。

    RDMP 旧规则中可出现 ``PEPERF=1`` 或 ``MH4YN2`` 这类 INPUT token。
    它们没有 selector，跨项目时无法知道应绑定到哪个字段；若直接复制，会把
    来源项目的内部变量名带入目标项目。数值、日期、布尔/空值和已加引号的常量
    可以安全保留，其余疑似原文表达式一律要求人工映射。
    """
    invalid: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if value.get('type') == 'INPUT':
                text = str(value.get('content') or '').strip()
                if not text:
                    return
                quoted = len(text) >= 2 and text[0] in "'\"" and text[-1] == text[0]
                literal = (
                    quoted
                    or _NUMBER_LITERAL.fullmatch(text) is not None
                    or _DATE_LITERAL.fullmatch(text) is not None
                    or text.lower() in {'true', 'false', 'null'}
                )
                if not literal and (_RAW_IDENTIFIER.search(text) or _RAW_EXPRESSION_OPERATOR.search(text)):
                    invalid.append(text)
                return
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(expression)
    return list(dict.fromkeys(invalid))


def _unbound_condition_reason(ast: dict, *, label: str) -> str:
    raw_inputs = unbound_reference_inputs((ast.get('condition') or {}).get('expression'))
    if raw_inputs:
        return f'{label}含无法重绑定的原文变量: {"、".join(raw_inputs[:3])}'
    return ''


def binding_key(reference: dict) -> str:
    """源 AST 中对象的稳定绑定键；包含字段组，避免重复结构同名字段串绑。"""
    field = reference.get('field') or {}
    form = reference.get('form') or {}
    visit = reference.get('visit') or {}
    groups = [node for node in (reference.get('nodes') or []) if node.get('node_type') == 4]
    group = groups[-1] if groups else {}
    return ':'.join(str(part or '') for part in (
        visit.get('uid') or visit.get('oid'),
        form.get('uid') or form.get('oid'),
        group.get('uid') or group.get('oid'),
        field.get('uid') or field.get('oid'),
    ))


def compile_not_empty_guards(ast: dict, selector_bindings: dict[str, dict]) -> list[dict]:
    """编译 AST guards；不允许回用源项目 UID，缺失映射即明确报错。"""
    expressions = []
    missing = []
    for guard in ast.get('guards') or []:
        if guard.get('type') != 'NOT_EMPTY':
            continue
        reference = guard.get('operand') or {}
        key = binding_key(reference)
        selector = selector_bindings.get(key)
        if not selector:
            missing.append(key)
            continue
        expressions.append(build_not_na_expression(selector))
    if missing:
        raise ValueError(f'缺少 {len(missing)} 个字段的当前项目路径映射: {", ".join(missing[:3])}')
    return build_and_expression(expressions)


def rebind_expression(expression: Any, selector_bindings: dict[str, dict]) -> Any:
    """深度复制表达式，并以当前项目 selector 替换每一个来源 selector。

    不依赖表达式字符串，而是保留 JSON token 的函数、括号、比较符和常量。这样
    TIME_DIFF / DATE_APART 等的写法不会被二次猜测，同时绝不回用来源项目 UID。
    """
    missing: list[str] = []

    def walk(value: Any) -> Any:
        if isinstance(value, dict):
            if value.get('type') == 'SELECTOR':
                key = binding_key(selector_reference(value))
                selector = selector_bindings.get(key)
                if not selector:
                    missing.append(key)
                    return None
                return copy.deepcopy(selector)
            return {key: walk(child) for key, child in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return copy.deepcopy(value)

    rebound = walk(expression)
    if missing:
        unique_missing = list(dict.fromkeys(missing))
        raise ValueError(
            f'缺少 {len(unique_missing)} 个字段的当前项目路径映射: '
            f'{", ".join(unique_missing[:3])}'
        )
    return rebound


def compile_time_date_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """编译“非空 + 时间/日期比较”的逻辑核查详情，供 grammarCheck 预检。

    仅接受完整 JSON 中已识别的时间/日期函数；其他规则类型应走各自的编译器，
    不在这里用不可靠的通用转换冒充支持。
    """
    if ast.get('scene') != 'LOGIC_CHECK':
        raise ValueError('当前仅支持 LOGIC_CHECK 场景的时间/日期规则')

    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    condition_functions = set((ast.get('condition') or {}).get('functions') or [])
    time_functions = assertion_functions & TIME_DATE_FUNCTIONS
    if not time_functions:
        raise ValueError('该规则不是已支持的时间/日期比较规则')
    unsupported_assertion = assertion_functions - TIME_DATE_FUNCTIONS
    unsupported_condition = condition_functions - SAFE_CONDITION_FUNCTIONS
    if unsupported_assertion or unsupported_condition:
        unsupported = sorted(unsupported_assertion | unsupported_condition)
        raise ValueError(f'时间/日期编译暂不支持的函数: {", ".join(unsupported)}')
    raw_reason = _unbound_condition_reason(ast, label='时间/日期条件')
    if raw_reason:
        raise ValueError(raw_reason)

    condition = (ast.get('condition') or {}).get('expression')
    assertion = (ast.get('assertion') or {}).get('expression')
    if not isinstance(assertion, list) or not assertion:
        raise ValueError('时间/日期规则缺少结果表达式')
    return _build_logic_check_detail(ast, selector_bindings, condition, assertion)


def compile_not_empty_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """编译仅由 NOT_NA 组成的纯/单/多数据点非空逻辑核查。"""
    if ast.get('scene') != 'LOGIC_CHECK':
        raise ValueError('当前仅支持 LOGIC_CHECK 场景的非空规则')
    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    condition_functions = set((ast.get('condition') or {}).get('functions') or [])
    if assertion_functions != {'NOT_NA'} or not condition_functions.issubset({'NOT_NA'}):
        raise ValueError('该规则不是可安全逆向构建的纯非空规则')
    raw_reason = _unbound_condition_reason(ast, label='非空条件')
    if raw_reason:
        raise ValueError(raw_reason)
    assertion = (ast.get('assertion') or {}).get('expression')
    if not isinstance(assertion, list) or not assertion:
        raise ValueError('非空规则缺少结果表达式')
    return _build_logic_check_detail(
        ast, selector_bindings, (ast.get('condition') or {}).get('expression'), assertion,
    )


def compile_required_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """编译 DVP 现有生成器产出的 IS_NA 必填/条件必填规则。"""
    if ast.get('scene') != 'LOGIC_CHECK':
        raise ValueError('当前仅支持 LOGIC_CHECK 场景的必填规则')
    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    # 条件必填的 condition 通常是 selector + EQUAL + INPUT，没有函数；保留 token
    # 后重绑定即可，不把条件值或关系符重新猜一遍。
    if assertion_functions != {'IS_NA'}:
        raise ValueError('该规则不是可安全逆向构建的必填规则')
    raw_reason = _unbound_condition_reason(ast, label='必填条件')
    if raw_reason:
        raise ValueError(raw_reason)
    assertion = (ast.get('assertion') or {}).get('expression')
    if not isinstance(assertion, list) or not assertion:
        raise ValueError('必填规则缺少结果表达式')
    return _build_logic_check_detail(
        ast, selector_bindings, (ast.get('condition') or {}).get('expression'), assertion,
    )


def rebindable_logic_check_unsupported_functions(ast: dict) -> set[str]:
    """返回真实样本之外的函数，供预览和画像使用。"""
    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    condition_functions = set((ast.get('condition') or {}).get('functions') or [])
    return (assertion_functions - REBINDABLE_RESULT_FUNCTIONS) | (
        condition_functions - REBINDABLE_CONDITION_FUNCTIONS
    )


def is_rebindable_logic_check(ast: dict) -> bool:
    """判断是否可在不猜测语义的前提下重绑定为目标项目规则。"""
    assertion = (ast.get('assertion') or {}).get('expression')
    return (
        ast.get('scene') == 'LOGIC_CHECK'
        and bool(ast.get('target'))
        and isinstance(assertion, list)
        and bool(assertion)
        and not rebindable_logic_check_unsupported_functions(ast)
        and not _unbound_condition_reason(ast, label='逻辑核查条件')
    )


def compile_rebindable_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """重绑定 09 真实规则库中已验证的逻辑核查 token。

    对范围、包含、数值转换和站点函数等表达式，直接复用 RDMP 详情 JSON 的
    FUNCTION / SYMBOL / INPUT token；仅替换项目相关的 SELECTOR。因此不需要也
    不允许通过规则名称或自然语言重新推断表达式。
    """
    if ast.get('scene') != 'LOGIC_CHECK':
        raise ValueError('当前仅支持 LOGIC_CHECK 场景的安全逆向构建')
    assertion = (ast.get('assertion') or {}).get('expression')
    if not isinstance(assertion, list) or not assertion:
        raise ValueError('规则缺少结果表达式')
    unsupported = sorted(rebindable_logic_check_unsupported_functions(ast))
    if unsupported:
        raise ValueError(f'该规则含暂不支持逆向构建的函数: {", ".join(unsupported)}')
    raw_reason = _unbound_condition_reason(ast, label='逻辑核查条件')
    if raw_reason:
        raise ValueError(raw_reason)
    return _build_logic_check_detail(
        ast, selector_bindings, (ast.get('condition') or {}).get('expression'), assertion,
    )


def activation_unsupported_reason(ast: dict) -> str:
    """返回激活 AST 不可安全重绑定的明确原因。"""
    scene = ast.get('scene')
    if scene not in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        return '规则不是激活场景'
    targets = ast.get('targets') or []
    if not targets:
        return '激活规则缺少目标对象'
    unsupported_functions = sorted(
        set((ast.get('condition') or {}).get('functions') or []) - REBINDABLE_CONDITION_FUNCTIONS
    )
    if unsupported_functions:
        return f'激活条件含暂不支持函数: {", ".join(unsupported_functions)}'
    raw_reason = _unbound_condition_reason(ast, label='激活条件')
    if raw_reason:
        return raw_reason
    unsupported_types = sorted(str(item) for item in {
        (item.get('reference') or {}).get('field', {}).get('node_type')
        for item in targets if isinstance(item, dict)
    } - {2, 3, 4, 6})
    if unsupported_types:
        return f'激活目标含尚未验证的节点类型: {", ".join(unsupported_types)}'
    return ''


def is_rebindable_activation(ast: dict) -> bool:
    return not activation_unsupported_reason(ast)


def compile_rebindable_activation(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """保留激活目标与条件 token，仅替换为当前项目 selector。"""
    reason = activation_unsupported_reason(ast)
    if reason:
        raise ValueError(reason)
    target_objs = []
    for item in ast.get('targets') or []:
        reference = item.get('reference') or {}
        key = binding_key(reference)
        target = selector_bindings.get(key)
        if not target:
            raise ValueError(f'缺少激活目标的当前项目路径映射: {key}')
        target_objs.append({
            'entry': item.get('entry', 1),
            'selectObj': copy.deepcopy(target),
            'frontStyle': item.get('front_style'),
        })
    condition = (ast.get('condition') or {}).get('expression')
    if not isinstance(condition, list) or not condition:
        raise ValueError('激活规则缺少条件表达式')
    return build_activation_detail(
        scene=ast['scene'], target_objs=target_objs,
        condition_exp=rebind_expression(condition, selector_bindings),
    )


def derivation_unsupported_reason(ast: dict) -> str:
    if ast.get('scene') != 'DERIVED_CALCULATE':
        return '规则不是衍生计算场景'
    if not ast.get('target'):
        return '衍生计算规则缺少目标对象'
    unsupported_functions = sorted(
        set((ast.get('condition') or {}).get('functions') or []) - REBINDABLE_CONDITION_FUNCTIONS
    )
    if unsupported_functions:
        return f'衍生计算条件含暂不支持函数: {", ".join(unsupported_functions)}'
    raw_reason = _unbound_condition_reason(ast, label='衍生计算条件')
    if raw_reason:
        return raw_reason
    return ''


def is_rebindable_derivation(ast: dict) -> bool:
    return not derivation_unsupported_reason(ast)


def compile_rebindable_derivation(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """重绑定真实 RDMP 衍生计算结构，不填充来源 JSON 中不存在的公式。"""
    reason = derivation_unsupported_reason(ast)
    if reason:
        raise ValueError(reason)
    target_key = binding_key(ast.get('target') or {})
    target = selector_bindings.get(target_key)
    if not target:
        raise ValueError(f'缺少衍生计算目标的当前项目路径映射: {target_key}')
    condition = (ast.get('condition') or {}).get('expression')
    derivation = ast.get('derivation') or {}
    return {
        'scene': 'DERIVED_CALCULATE',
        'targetObj': copy.deepcopy(target),
        'completeNlp': copy.deepcopy(derivation.get('complete_nlp')),
        'conditionExp': rebind_expression(condition, selector_bindings) if condition else [],
        'conditionExpStr': derivation.get('condition_expression_string') or '',
    }


def compile_supported_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """选择已实现的安全编译器；未知写法明确拒绝，不降级成猜测规则。"""
    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    if assertion_functions & TIME_DATE_FUNCTIONS:
        return compile_time_date_logic_check(ast, selector_bindings)
    if assertion_functions == {'NOT_NA'}:
        return compile_not_empty_logic_check(ast, selector_bindings)
    if assertion_functions == {'IS_NA'}:
        return compile_required_logic_check(ast, selector_bindings)
    return compile_rebindable_logic_check(ast, selector_bindings)


def compile_supported_rule(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """编译当前已验证的逻辑核查或激活规则。"""
    if ast.get('scene') == 'LOGIC_CHECK':
        return compile_supported_logic_check(ast, selector_bindings)
    if ast.get('scene') in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        return compile_rebindable_activation(ast, selector_bindings)
    if ast.get('scene') == 'DERIVED_CALCULATE':
        return compile_rebindable_derivation(ast, selector_bindings)
    raise ValueError('当前仅支持逻辑核查、激活及已验证结构的衍生计算规则的安全逆向构建')


def _build_logic_check_detail(
    ast: dict,
    selector_bindings: dict[str, dict],
    condition: Any,
    assertion: list[dict],
) -> dict:
    target_reference = ast.get('target') or {}
    target_key = binding_key(target_reference)
    target = selector_bindings.get(target_key)
    if not target:
        raise ValueError(f'缺少目标字段的当前项目路径映射: {target_key}')
    return build_logic_check_detail(
        target_obj=copy.deepcopy(target),
        result_exp=rebind_expression(assertion, selector_bindings),
        query_exp=build_query_expression(str(ast.get('query_text') or '')),
        condition_exp=rebind_expression(condition, selector_bindings) if condition else None,
        iff=ast.get('iff'),
        trigger_query=True if ast.get('trigger_query') is None else bool(ast.get('trigger_query')),
    )
