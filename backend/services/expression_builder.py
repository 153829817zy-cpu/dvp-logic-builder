from typing import Optional


def build_is_na_expression(field_selector: dict) -> list[dict]:
    return [
        {'type': 'FUNCTION', 'subType': 'IS_NA', 'expCode': 'isNA'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_not_na_expression(field_selector: dict) -> list[dict]:
    """构建 notNA(字段)：用于后续时间、范围等规则的非空保护条件。"""
    return [
        {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_and_expression(expressions: list[list[dict]]) -> list[dict]:
    """用 RDMP AND 符号连接多个表达式，空表达式安全忽略。"""
    result: list[dict] = []
    for expression in expressions:
        if not expression:
            continue
        if result:
            # RDMP 的真实 conditionExp 在逻辑连接符两侧保留 INPUT 空白节点；
            # 缺少它时 grammarCheck 会把 notNA(A)AndB='x' 解析为非法表达式。
            result.append({'type': 'INPUT', 'content': ' '})
            result.append({'type': 'SYMBOL', 'subType': 'AND', 'code': '&&'})
            result.append({'type': 'INPUT', 'content': ' '})
        result.extend(expression)
    return result


def build_or_expression(expressions: list[list[dict]]) -> list[dict]:
    result: list[dict] = []
    for expression in expressions:
        if not expression:
            continue
        if result:
            # 与 AND 一样，RDMP 需要连接符两侧的 INPUT 空白节点；否则会被
            # 序列化为 A='x'OrA='y'，grammarCheck 无法解析。
            result.append({'type': 'INPUT', 'content': ' '})
            result.append({'type': 'SYMBOL', 'subType': 'OR', 'code': '||'})
            result.append({'type': 'INPUT', 'content': ' '})
        result.extend(expression)
    return result


def build_group_expression(expression: list[dict]) -> list[dict]:
    """为 AND 中的 OR 子句保留 RDMP 所需的括号优先级。"""
    if not expression:
        return []
    # 09 真实规则以 INPUT 节点承载括号，而非 LEFT_BRACKET/RIGHT_BRACKET 符号。
    return [
        {'type': 'INPUT', 'content': '('},
        *expression,
        {'type': 'INPUT', 'content': ' )'},
    ]


def build_time_diff_expression(left_selector: dict, right_selector: dict) -> list[dict]:
    return [
        {'type': 'FUNCTION', 'subType': 'TIME_DIFF', 'expCode': 'timeDiff'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(left_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(right_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_not_time_serial_expression(
    left_selector: dict,
    right_selector: dict,
    *,
    unit: str,
    lower_bound: str,
    upper_bound: str,
) -> list[dict]:
    """构建 notTimeSerial(开始, 结束, 单位, 下限, 上限)。"""
    if unit not in {'yy', 'MM', 'ww', 'dd', 'hh', 'mm', 'ss'}:
        raise ValueError(f'不支持的 notTimeSerial 时间单位: {unit}')
    return [
        {'type': 'FUNCTION', 'subType': 'NOT_TIME_SERIAL', 'expCode': 'notTimeSerial'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(left_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(right_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': f"'{unit}'"},
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': str(lower_bound)},
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': str(upper_bound)},
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_time_diff_within_a_day_expression(
    left_selector: dict, right_selector: dict, *, unit: str = 'mm'
) -> list[dict]:
    """构建 timeDiffWithinADay('mm', 时间A, 时间B)。

    09 规则样本以该函数处理纯时间控件，不能与日期字段的 timeDiff 混用。
    """
    return [
        {'type': 'FUNCTION', 'subType': 'TIME_DIFF_WITHIN_A_DAY', 'expCode': 'timeDiffWithinADay'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        {'type': 'INPUT', 'content': f"'{unit}'"},
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(left_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(right_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_to_time_stamp_expression(date_selector: dict, time_selector: dict) -> list[dict]:
    """构建 toTimeStamp(日期, 时间)，用于日期时间组合先后比较。"""
    return [
        {'type': 'FUNCTION', 'subType': 'TO_TIME_STAMP', 'expCode': 'toTimeStamp'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(date_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(time_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_to_number_expression(field_selector: dict) -> list[dict]:
    """构建 toNumber(字段)，与 09 样本的数值计算规则保持一致。"""
    return [
        {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_binary_expression(left: list[dict], operator: str, right: list[dict]) -> list[dict]:
    """连接两个已构建表达式；当前只开放真实样本已验证的比较/减法符号。"""
    symbols = {
        'LT': {'subType': 'LESS_THAN', 'code': '<'},
        'GT': {'subType': 'GREATER_THAN', 'code': '>'},
        'LTE': {'subType': 'LESS_THAN_OR_EQUAL', 'code': '<='},
        'GTE': {'subType': 'GREATER_THAN_OR_EQUAL', 'code': '>='},
        'EQUAL': {'subType': 'EQUAL', 'code': '='},
        'NOT_EQUAL': {'subType': 'NOT_EQUAL', 'code': '!='},
        'PLUS': {'subType': 'PLUS', 'code': '+'},
        'MINUS': {'subType': 'MINUS', 'code': '-'},
        'MULTIPLY': {'subType': 'MULTIPLY', 'code': '*'},
        'DIVISION': {'subType': 'DIVISION', 'code': '/'},
    }
    symbol = symbols.get(operator)
    if not symbol:
        raise ValueError(f'不支持的二元表达式操作符: {operator}')
    return [*left, {'type': 'SYMBOL', **symbol}, *right]


def build_arithmetic_expression(tokens: list[dict], field_selectors: dict[str, dict]) -> list[dict]:
    """把 DVP 已解析的受限四则运算 token 编译为 RDMP conditionExp。

    字段不存在或 token 非法时抛错，调用方会将该条标为失败，不会创建一个
    语义不完整的衍生规则。
    """
    operator_map = {
        '+': {'subType': 'PLUS', 'code': '+'},
        '-': {'subType': 'MINUS', 'code': '-'},
        '*': {'subType': 'MULTIPLY', 'code': '*'},
        '/': {'subType': 'DIVISION', 'code': '/'},
    }
    expression: list[dict] = []
    for token in tokens:
        kind = token.get('kind')
        value = str(token.get('value') or '')
        if kind == 'FIELD':
            expression.extend(_formula_field_expression(value, field_selectors))
        elif kind == 'FUNCTION':
            name = str(token.get('name') or '').upper()
            arguments = token.get('arguments') or []
            if name == 'FLOOR' and len(arguments) == 1:
                expression.extend(build_floor_expression(_formula_argument_expression(arguments[0], field_selectors)))
            elif name == 'GET_SCORE' and len(arguments) == 2:
                score_type = str((arguments[1] or {}).get('value') or '')
                expression.extend(build_get_score_expression(
                    _formula_argument_expression(arguments[0], field_selectors), score_type,
                ))
            else:
                raise ValueError(f'不支持的衍生公式函数或参数: {name}')
        elif kind == 'NUMBER':
            expression.append({'type': 'INPUT', 'content': value})
        elif kind == 'OPERATOR' and value in operator_map:
            expression.append({'type': 'SYMBOL', **operator_map[value]})
        elif kind == 'LPAREN':
            expression.append({'type': 'INPUT', 'content': '('})
        elif kind == 'RPAREN':
            expression.append({'type': 'INPUT', 'content': ')'})
        else:
            raise ValueError(f'不支持的衍生公式 token: {kind}:{value}')
    return expression


def _formula_argument_expression(argument: dict, field_selectors: dict[str, dict]) -> list[dict]:
    kind = argument.get('kind')
    if kind == 'FIELD':
        return _formula_field_expression(str(argument.get('value') or ''), field_selectors)
    if kind == 'NUMBER':
        return [{'type': 'INPUT', 'content': str(argument.get('value') or '')}]
    raise ValueError(f'不支持的函数参数: {kind}')


def _formula_field_expression(label: str, field_selectors: dict[str, dict]) -> list[dict]:
    selector = field_selectors.get(label)
    if not selector:
        raise ValueError(f'衍生公式字段「{label}」未解析到 RDMP 对象')
    return [_clone_selector(selector)]


def build_date_apart_expression(left_selector: dict, right_selector: dict) -> list[dict]:
    """构建 RDMP 的 dateApart(日期A, 日期B) 表达式。

    09 完整规则 JSON 中 DATE_APART 使用的正是该函数；它与 timeDiff
    是不同的 RDMP 规则函数，返回两个日期的日间隔，适合 DVP 中明确写出
    "前者较后者间隔天数" 的规则。
    """
    return [
        {'type': 'FUNCTION', 'subType': 'DATE_APART', 'expCode': 'dateApart'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(left_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(right_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_include_expression(field_selector: dict, value: str, *, negate: bool = False) -> list[dict]:
    """构建 include/notInclude(字段, '值')，用于多选或文本包含核查。"""
    return [
        {
            'type': 'FUNCTION',
            'subType': 'NOT_INCLUDE' if negate else 'INCLUDE',
            'expCode': 'notInclude' if negate else 'include',
        },
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': f"'{value}'"},
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_numeric_comparison_expression(left_selector: dict, operator: str, value: str) -> list[dict]:
    symbol = {
        'GT': {'subType': 'GREATER_THAN', 'code': '>'},
        'LT': {'subType': 'LESS_THAN', 'code': '<'},
        'GTE': {'subType': 'GREATER_THAN_OR_EQUAL', 'code': '>='},
        'LTE': {'subType': 'LESS_THAN_OR_EQUAL', 'code': '<='},
    }.get(operator)
    if not symbol:
        raise ValueError(f'不支持的数值比较操作符: {operator}')
    return [_clone_selector(left_selector), {'type': 'SYMBOL', **symbol}, {'type': 'INPUT', 'content': str(value)}]


def build_range_expression(field_selector: dict, lower_value: str, upper_value: str, *, negate: bool = False) -> list[dict]:
    """构建 inRange/notInRange(字段, 下限, 上限, 1)。

    第四个参数 ``1`` 与 09 完整规则中的 token 一致；仅接受解析器已经验证的
    数字边界，避免把自由文本范围直接写入 RDMP 表达式。
    """
    return [
        {'type': 'FUNCTION', 'subType': 'NOT_IN_RANGE' if negate else 'IN_RANGE', 'expCode': 'notInRange' if negate else 'inRange'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': str(lower_value)},
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': str(upper_value)},
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        {'type': 'INPUT', 'content': '1'},
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_equal_expression(field_selector: dict, value: str) -> list[dict]:
    return [
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'EQUAL', 'code': '='},
        {'type': 'INPUT', 'content': value},
    ]


def build_not_equal_expression(field_selector: dict, value: str) -> list[dict]:
    return [
        _clone_selector(field_selector),
        {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='},
        {'type': 'INPUT', 'content': value},
    ]


def build_floor_expression(value_expression: list[dict]) -> list[dict]:
    """构建 floor(x)，仅用于 DVP 明确写出的衍生计算公式。"""
    return _build_expression_function('FLOOR', 'floor', [value_expression])


def build_get_score_expression(field_expression: list[dict], score_type: str) -> list[dict]:
    """构建 getScore(量表字段, 计分类型)。"""
    if not str(score_type).isdigit():
        raise ValueError('getScore 计分类型必须是整数')
    return _build_expression_function(
        'GET_SCORE', 'getScore', [field_expression, [{'type': 'INPUT', 'content': str(score_type)}]],
    )


def build_get_site_code_equals_expression(site_code: str) -> list[dict]:
    """构建 getSiteCode(#var_code) = '中心编码' 条件。"""
    code = str(site_code or '').strip()
    if not code or not all(char.isalnum() or char in {'-', '_'} for char in code):
        raise ValueError('中心编码仅支持字母、数字、连字符和下划线')
    return [
        *_build_expression_function('GET_SITE_CODE', 'getSiteCode', [[{'type': 'INPUT', 'content': '#var_code'}]]),
        {'type': 'SYMBOL', 'subType': 'EQUAL', 'code': '='},
        {'type': 'INPUT', 'content': f"'{code}'"},
    ]


def _build_expression_function(sub_type: str, exp_code: str, arguments: list[list[dict]]) -> list[dict]:
    expression = [
        {'type': 'FUNCTION', 'subType': sub_type, 'expCode': exp_code},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
    ]
    for index, argument in enumerate(arguments):
        if index:
            expression.append({'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','})
        expression.extend(argument)
    expression.append({'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'})
    return expression


def build_lb_is_normal_expression(
    inspect_result_selector: dict, normal_range_selector: dict
) -> list[dict]:
    """构建 lbIsNormal(检查结果, 正常值范围) AST 节点数组。"""
    return [
        {'type': 'FUNCTION', 'subType': 'LB_IS_NORMAL', 'expCode': 'lbIsNormal'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(inspect_result_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(normal_range_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_not_lb_is_normal_expression(
    inspect_result_selector: dict, normal_range_selector: dict
) -> list[dict]:
    """构建 notLbIsNormal(检查结果, 正常值范围) AST 节点数组。"""
    return [
        {'type': 'FUNCTION', 'subType': 'NOT_LB_IS_NORMAL', 'expCode': 'notLbIsNormal'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(inspect_result_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(normal_range_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_query_expression(text: str) -> list[dict]:
    return [{'type': 'INPUT', 'content': text or ''}]


def build_logic_check_detail(
    *,
    target_obj: dict,
    result_exp: list[dict],
    query_exp: list[dict],
    condition_exp: Optional[list[dict]] = None,
    iff: Optional[bool] = False,
    trigger_query: bool = True,
) -> dict:
    detail = {
        'scene': 'LOGIC_CHECK',
        'targetObj': target_obj,
        'resultExp': result_exp,
        'triggerQuery': trigger_query,
        'queryExp': query_exp,
        'iff': iff if condition_exp else None,
        'conditionExp': condition_exp if condition_exp else None,
    }
    return detail


def build_activation_detail(*, scene: str, target_objs: list[dict], condition_exp: list[dict]) -> dict:
    if scene not in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        raise ValueError(f'不支持的激活场景: {scene}')
    return {
        'scene': scene,
        'targetObjs': target_objs,
        'completeNlp': None,
        'conditionExp': condition_exp,
        'conditionExpStr': '',
    }


def build_bmi_expression(height_selector: dict, weight_selector: dict) -> list[dict]:
    """构建 RDMP 已验证的 bmi(身高, 体重) 衍生计算表达式。"""
    return [
        {'type': 'FUNCTION', 'subType': 'BMI', 'expCode': 'bmi'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(height_selector),
        {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','},
        _clone_selector(weight_selector),
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]


def build_derived_calculate_detail(*, target_obj: dict, condition_exp: list[dict]) -> dict:
    return {
        'scene': 'DERIVED_CALCULATE',
        'targetObj': target_obj,
        'completeNlp': None,
        'conditionExp': condition_exp,
        'conditionExpStr': '',
    }


def build_create_rule_payload(
    *,
    oid: str,
    name: str,
    desc: str,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    detail: dict,
) -> dict:
    return {
        'oid': oid,
        'name': name,
        'desc': desc,
        'scene': detail.get('scene') or 'LOGIC_CHECK',
        'status': 'ENABLE',
        'projectId': project_id,
        'versionId': version_id,
        'snapshotId': snapshot_id,
        'detail': detail,
    }


def _clone_selector(selector: dict) -> dict:
    import copy
    cloned = copy.deepcopy(selector)
    return cloned
