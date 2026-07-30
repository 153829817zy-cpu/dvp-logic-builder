import re
from typing import Any

from services.dvp_parser import ParsedCheck

_PARSED_CHECK_FIELDS = set(ParsedCheck.__dataclass_fields__.keys()) - {'dvp_row'}


def _sanitize_oid_prefix(form_oid: str) -> str:
    oid = (form_oid or '').strip()
    if not oid:
        return ''
    return re.sub(r'[^0-9A-Za-z_\-]+', '', oid)


def generate_rules(parsed_checks: list[dict]) -> list[dict]:
    form_counters: dict[str, int] = {}
    results = []
    for check in parsed_checks:
        row = check.get('dvp_row', {})
        if row.get('check_id'):
            results.append(generate_single_rule(check, form_seq=0))
            continue

        form_oid = _sanitize_oid_prefix(row.get('form_oid', ''))
        if not form_oid:
            form_name = row.get('form_name') or '未填写表单名'
            raise ValueError(f'表单「{form_name}」缺少 RDMP 表单 OID，无法生成规则 OID')
        form_counters[form_oid] = form_counters.get(form_oid, 0) + 1
        results.append(generate_single_rule(check, form_seq=form_counters[form_oid]))
    return results


def generate_single_rule(check: dict, form_seq: int = 0) -> dict:
    parsed = ParsedCheck(**{k: v for k, v in check.items() if k in _PARSED_CHECK_FIELDS})
    parsed.dvp_row = check.get('dvp_row', {})
    row = parsed.dvp_row

    form_oid = _sanitize_oid_prefix(row.get('form_oid', ''))

    if row.get('check_id'):
        oid = row['check_id']
    elif form_seq > 0 and form_oid:
        oid = f"{form_oid}_{str(form_seq).zfill(3)}"
    else:
        form_name = row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」缺少 RDMP 表单 OID，无法生成规则 OID')
    name = _build_rule_name(parsed, row)
    desc = row.get('query_desc', '')
    if not desc:
        form_name = row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」缺少质疑描述，无法生成逻辑规则')
    query_desc = desc

    rule = {
        'rule_oid': oid,
        'rule_name': name,
        'rule_desc': desc,
        'scene': 'LOGIC_CHECK',
        'scene_label': '逻辑核查',
        'check_type': parsed.check_type,
        'check_type_label': parsed.check_type_label,
        'visit': row.get('visit', ''),
        'form_name': row.get('form_name', ''),
        'target_field_label': parsed.target_field,
        'condition_field_label': parsed.condition_field,
        'condition_value': parsed.condition_value,
        'query_desc': query_desc,
        'needs_manual': parsed.needs_manual,
        'manual_reason': parsed.manual_reason,
        'confidence': parsed.confidence,
        'readable_rule': '',
        'logic_expression': '',
        'condition_expression': '',
        'result_expression': '',
        'trigger_mode': 'then',
        'detail': {},
    }

    if parsed.check_type == 'REQUIRED':
        rule.update(_build_required_rule(parsed, query_desc))
    elif parsed.check_type == 'CONDITIONAL_REQUIRED':
        rule.update(_build_conditional_required_rule(parsed, query_desc))
    elif parsed.check_type == 'LAB_NORMAL_CHECK':
        rule.update(_build_lab_normal_rule(parsed, query_desc))
    elif parsed.check_type == 'COMPARISON':
        rule.update(_build_comparison_placeholder(parsed, query_desc))
    else:
        rule.update(_build_custom_placeholder(parsed, query_desc))

    rule['detail'] = _build_detail_payload(rule, parsed)
    return rule


def _require_target(parsed: ParsedCheck) -> str:
    target = (parsed.target_field or '').strip()
    if not target:
        form_name = parsed.dvp_row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」无法从质疑描述解析目标字段，无法生成表达式')
    return target


def _require_conditional_parts(parsed: ParsedCheck) -> tuple[str, str, str]:
    target = _require_target(parsed)
    cond_field = (parsed.condition_field or '').strip()
    cond_val = (parsed.condition_value or '').strip()
    if not cond_field or not cond_val:
        form_name = parsed.dvp_row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」无法从质疑描述完整解析条件字段或条件值，无法生成条件表达式')
    return target, cond_field, cond_val


def _build_rule_name(parsed: ParsedCheck, row: dict) -> str:
    form = row.get('form_name', '')
    target = parsed.target_field or '待解析字段'
    if parsed.check_type == 'CONDITIONAL_REQUIRED':
        return f"{form}-{target}条件必填核查"
    if parsed.check_type == 'LAB_NORMAL_CHECK':
        return f"{form}-{target}实验室正常值核查"
    if parsed.check_type == 'REQUIRED':
        return f"{form}-{target}必填核查"
    return f"{form}-{target}逻辑核查"


def _build_required_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    target = _require_target(parsed)
    result_exp = f"isNA({target})"
    readable = query_desc
    # 与 RDMP 真实 logicRule 对齐：对于「目标」，期望{isNA(目标)}，则触发质疑
    logic_expression = f"对于「{target}」，期望{{{result_exp}}}，则触发质疑"

    return {
        'readable_rule': readable,
        'logic_expression': logic_expression,
        'result_expression': result_exp,
        'condition_expression': '',
        'condition_iff': None,
        'trigger_mode': 'then',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': False,
    }


def _build_conditional_required_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    target, cond_field, cond_val = _require_conditional_parts(parsed)
    result_exp = f"isNA({target})"
    # RDMP logicRule 中条件不带空格：是否再次签署知情同意书='是'
    condition_exp = f"{cond_field}='{cond_val}'"
    readable = query_desc
    # 与 RDMP 真实 logicRule 对齐：对于「目标」，当{条件}，期望{isNA(目标)}，则触发质疑
    # 注意 RDMP 的"当"在"期望"之前，与通用模板不同
    logic_expression = (
        f"对于「{target}」，当{{{condition_exp}}}，期望{{{result_exp}}}，则触发质疑"
    )

    return {
        'readable_rule': readable,
        'logic_expression': logic_expression,
        'result_expression': result_exp,
        'condition_expression': condition_exp,
        'condition_iff': False,
        'trigger_mode': 'then',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': False,
    }


def _build_lab_normal_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    result_field = (parsed.lab_result_field or parsed.target_field or '').strip()
    range_field = (parsed.lab_range_field or '正常值范围').strip()
    cond_field = (parsed.condition_field or '').strip()
    cond_val = (parsed.condition_value or '').strip()
    cond_op = (parsed.condition_operator or '=').strip() or '='
    lab_function = (parsed.lab_function or '').strip()

    if not result_field or not range_field:
        form_name = parsed.dvp_row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」无法从质疑描述解析实验室检查结果或正常值范围字段')
    if not cond_field or not cond_val:
        form_name = parsed.dvp_row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」无法从质疑描述解析临床评估条件')
    if not lab_function:
        lab_function = 'notLbIsNormal' if cond_op == '=' and cond_val == '正常' else 'lbIsNormal'

    result_exp = f"{lab_function}({result_field}, {range_field})"
    if cond_op == '!=':
        condition_exp = f"{cond_field}!='{cond_val}'"
    else:
        condition_exp = f"{cond_field}='{cond_val}'"

    logic_expression = (
        f"对于「{result_field}」，当且仅当{{{condition_exp}}}，"
        f"期望{{{result_exp}}}，则触发质疑"
    )

    return {
        'readable_rule': query_desc,
        'logic_expression': logic_expression,
        'result_expression': result_exp,
        'condition_expression': condition_exp,
        'condition_iff': True,
        'trigger_mode': 'iff',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': False,
        'lab_function': lab_function,
        'lab_result_field': result_field,
        'lab_range_field': range_field,
        'condition_operator': cond_op,
    }


def _build_comparison_placeholder(parsed: ParsedCheck, query_desc: str) -> dict:
    target = _require_target(parsed)
    return {
        'readable_rule': query_desc,
        'logic_expression': f"对于<{target}>，期望 <待完善表达式>，则触发质疑",
        'result_expression': '<待完善>',
        'condition_expression': '',
        'condition_iff': None,
        'trigger_mode': 'then',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': True,
        'manual_reason': parsed.manual_reason or '比较/范围类核查需手工完善',
    }


def _build_custom_placeholder(parsed: ParsedCheck, query_desc: str) -> dict:
    target = _require_target(parsed)
    return {
        'readable_rule': query_desc,
        'logic_expression': f"对于<{target}>，期望 <待完善表达式>，则触发质疑",
        'result_expression': '<待完善>',
        'condition_expression': '',
        'condition_iff': None,
        'trigger_mode': 'then',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': True,
        'manual_reason': parsed.manual_reason or '需手工编写逻辑语句',
    }


def _build_detail_payload(rule: dict, parsed: ParsedCheck) -> dict:
    """生成接近 RDMP createRule 接口的 detail 结构（字段标签级，路径需人工配置）"""
    detail: dict[str, Any] = {
        'scene': 'LOGIC_CHECK',
        'targetObj': {
            'label': parsed.target_field,
            'formName': parsed.dvp_row.get('form_name', ''),
            'visit': parsed.dvp_row.get('visit', ''),
            'path': '<需在对象选择器中配置>',
            'attribute': 'value',
        },
        'resultExpStr': rule.get('result_expression', ''),
        'triggerQuery': rule.get('trigger_query', True),
        'queryExpStr': rule.get('query_desc', ''),
        'iff': rule.get('condition_iff'),
        'conditionExpStr': rule.get('condition_expression') or None,
    }
    if parsed.condition_field:
        detail['participateObjs'] = [{
            'label': parsed.condition_field,
            'formName': parsed.dvp_row.get('form_name', ''),
            'path': '<需在对象选择器中配置>',
            'attribute': 'value',
        }]
    if parsed.check_type == 'LAB_NORMAL_CHECK':
        participate = detail.setdefault('participateObjs', [])
        for label in (parsed.lab_range_field, parsed.condition_field):
            if not label:
                continue
            if any(obj.get('label') == label for obj in participate):
                continue
            participate.append({
                'label': label,
                'formName': parsed.dvp_row.get('form_name', ''),
                'path': '<需在对象选择器中配置>',
                'attribute': 'value',
            })
    return detail
