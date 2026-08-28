"""把来源规则 AST 安全重绑定为当前项目的 RDMP 表达式节点。"""

import copy
from typing import Any

from services.expression_builder import (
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


def binding_key(reference: dict) -> str:
    """源 AST 中字段的稳定绑定键；导入前须映射到当前项目真实 selector。"""
    field = reference.get('field') or {}
    form = reference.get('form') or {}
    visit = reference.get('visit') or {}
    return ':'.join(str(part or '') for part in (
        visit.get('uid') or visit.get('oid'),
        form.get('uid') or form.get('oid'),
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
    assertion = (ast.get('assertion') or {}).get('expression')
    if not isinstance(assertion, list) or not assertion:
        raise ValueError('必填规则缺少结果表达式')
    return _build_logic_check_detail(
        ast, selector_bindings, (ast.get('condition') or {}).get('expression'), assertion,
    )


def compile_supported_logic_check(ast: dict, selector_bindings: dict[str, dict]) -> dict:
    """选择已实现的安全编译器；未知写法明确拒绝，不降级成猜测规则。"""
    assertion_functions = set((ast.get('assertion') or {}).get('functions') or [])
    if assertion_functions & TIME_DATE_FUNCTIONS:
        return compile_time_date_logic_check(ast, selector_bindings)
    if assertion_functions == {'NOT_NA'}:
        return compile_not_empty_logic_check(ast, selector_bindings)
    if assertion_functions == {'IS_NA'}:
        return compile_required_logic_check(ast, selector_bindings)
    raise ValueError('该规则写法暂不支持逆向构建：目前支持必填、非空和时间/日期比较')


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
