from typing import Optional


def build_is_na_expression(field_selector: dict) -> list[dict]:
    return [
        {'type': 'FUNCTION', 'subType': 'IS_NA', 'expCode': 'isNA'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
        _clone_selector(field_selector),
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
        'scene': 'LOGIC_CHECK',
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
