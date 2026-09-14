import re

from services.dvp_parser import ParsedCheck

_PARSED_CHECK_FIELDS = set(ParsedCheck.__dataclass_fields__.keys()) - {'dvp_row'}


def _sanitize_oid_prefix(form_oid: str) -> str:
    oid = (form_oid or '').strip()
    if not oid:
        return ''
    return re.sub(r'[^0-9A-Za-z_\-]+', '', oid)


def generate_rules(parsed_checks: list[dict]) -> list[dict]:
    form_counters: dict[str, int] = {}
    # DVP 中的核查 ID 是用户可编辑字段，实际文件偶尔会出现重复。RDMP 要求
    # 规则 OID 全局唯一，因此在生成草案阶段统一修正，保证预览和推送使用同一 OID。
    explicit_oid_counts: dict[str, int] = {}
    for check in parsed_checks:
        check_id = str(check.get('dvp_row', {}).get('check_id') or '').strip()
        if check_id:
            explicit_oid_counts[check_id] = explicit_oid_counts.get(check_id, 0) + 1

    reserved_oids = set(explicit_oid_counts)
    used_oids: set[str] = set()
    explicit_oid_occurrences: dict[str, int] = {}
    results = []
    for position, check in enumerate(parsed_checks, start=1):
        row = check.get('dvp_row', {})
        if row.get('check_id'):
            rule = generate_single_rule(check, form_seq=0)
            original_oid = rule['rule_oid']
            occurrence = explicit_oid_occurrences.get(original_oid, 0) + 1
            explicit_oid_occurrences[original_oid] = occurrence
            if occurrence > 1:
                rule['rule_oid'] = _make_unique_duplicate_oid(
                    original_oid, occurrence, reserved_oids, used_oids
                )
                rule['original_rule_oid'] = original_oid
                rule['oid_adjustment'] = (
                    f'DVP 核查ID「{original_oid}」重复，已自动调整为「{rule["rule_oid"]}」'
                )
            used_oids.add(rule['rule_oid'])
            results.append(rule)
            continue

        form_oid = _sanitize_oid_prefix(row.get('form_oid', ''))
        if not form_oid:
            if check.get('needs_manual'):
                pending_oid = f'PENDING_{position:04d}'
                while pending_oid in reserved_oids or pending_oid in used_oids:
                    pending_oid = f'{pending_oid}_2'
                rule = generate_single_rule(check, fallback_oid=pending_oid)
                used_oids.add(rule['rule_oid'])
                results.append(rule)
                continue
            form_name = row.get('form_name') or '未填写表单名'
            raise ValueError(f'表单「{form_name}」缺少 RDMP 表单 OID，无法生成规则 OID')
        form_counters[form_oid] = form_counters.get(form_oid, 0) + 1
        rule = generate_single_rule(check, form_seq=form_counters[form_oid])
        # 自动编号理论上不会重复；此处仍做保护，避免与 DVP 中已填写的核查 ID 冲突。
        if rule['rule_oid'] in used_oids or rule['rule_oid'] in reserved_oids:
            original_oid = rule['rule_oid']
            rule['rule_oid'] = _make_unique_duplicate_oid(
                original_oid, 2, reserved_oids, used_oids
            )
            rule['original_rule_oid'] = original_oid
            rule['oid_adjustment'] = (
                f'自动生成的规则 OID「{original_oid}」冲突，已调整为「{rule["rule_oid"]}」'
            )
        used_oids.add(rule['rule_oid'])
        results.append(rule)
    return results


def _make_unique_duplicate_oid(
    original_oid: str,
    occurrence: int,
    reserved_oids: set[str],
    used_oids: set[str],
) -> str:
    """为重复 OID 生成 RDMP 可接受且不与已有 ID 冲突的后缀。"""
    suffix = max(occurrence, 2)
    while True:
        candidate = f'{original_oid}_{suffix:03d}'
        if candidate not in reserved_oids and candidate not in used_oids:
            return candidate
        suffix += 1


def generate_single_rule(check: dict, form_seq: int = 0, fallback_oid: str = '') -> dict:
    parsed = ParsedCheck(**{k: v for k, v in check.items() if k in _PARSED_CHECK_FIELDS})
    parsed.dvp_row = check.get('dvp_row', {})
    row = parsed.dvp_row

    form_oid = _sanitize_oid_prefix(row.get('form_oid', ''))

    if row.get('check_id'):
        oid = row['check_id']
    elif form_seq > 0 and form_oid:
        oid = f"{form_oid}_{str(form_seq).zfill(3)}"
    elif fallback_oid:
        oid = fallback_oid
    else:
        form_name = row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」缺少 RDMP 表单 OID，无法生成规则 OID')
    name = _build_rule_name(parsed, row)
    if row.get('expanded_visit'):
        name = f"{name}（{row['expanded_visit']}）"
    desc = row.get('query_desc', '')
    if parsed.check_type == 'DERIVED_CALCULATE' and (not desc or desc.strip() == '/'):
        desc = f"[{parsed.target_field}]由{'、'.join(parsed.derived_input_fields)}自动计算，请核对。"
    if not desc:
        # 读取器会把缺少质疑描述的源行保留为 CUSTOM/人工完善，便于用户定位
        # 原 Excel 行。这里不能再让一条不完整记录中断整份 DVP 草案生成。
        if parsed.needs_manual:
            desc = f"DVP 第 {row.get('row_index', '')} 行缺少质疑描述，请人工补充。"
            parsed.manual_reason = parsed.manual_reason or 'DVP 缺少质疑描述，无法生成逻辑规则'
        else:
            form_name = row.get('form_name') or '未填写表单名'
            raise ValueError(f'表单「{form_name}」缺少质疑描述，无法生成逻辑规则')
    query_desc = desc

    rule = {
        'rule_oid': oid,
        'rule_name': name,
        'rule_desc': desc,
        'scene': parsed.check_type if parsed.check_type in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION', 'DERIVED_CALCULATE') else 'LOGIC_CHECK',
        'scene_label': {'INTABLE_ACTIVATION': '表内激活', 'DYNAMIC_ACTIVATION': '动态激活', 'DERIVED_CALCULATE': '衍生计算'}.get(parsed.check_type, '逻辑核查'),
        'check_type': parsed.check_type,
        'check_type_label': parsed.check_type_label,
        'source_kind': row.get('source_kind', 'LOGIC_CHECK'),
        'source_kind_label': {
            'LOGIC_CHECK': '逻辑核查',
            'DYNAMIC_RULE': '动态规则',
            'OTHER_RULE': '其他规则',
        }.get(row.get('source_kind', 'LOGIC_CHECK'), '逻辑核查'),
        'visit': row.get('visit', ''),
        'form_name': row.get('form_name', ''),
        'target_field_label': parsed.target_field,
        'target_visit': parsed.target_visit,
        'target_form': parsed.target_form,
        'target_group': parsed.target_group,
        'condition_field_label': parsed.condition_field,
        'condition_value': parsed.condition_value,
        'lab_normal_range_field': parsed.lab_normal_range_field,
        'lab_use_not_lb': parsed.lab_use_not_lb,
        'lab_condition_operator': parsed.lab_condition_operator,
        'comparison_operator': parsed.comparison_operator,
        'comparison_right_field': parsed.comparison_right_field,
        'comparison_right_visit': parsed.comparison_right_visit,
        'comparison_right_form': parsed.comparison_right_form,
        'comparison_right_group': parsed.comparison_right_group,
        'comparison_left_auxiliary_field': parsed.comparison_left_auxiliary_field,
        'comparison_left_auxiliary_visit': parsed.comparison_left_auxiliary_visit,
        'comparison_left_auxiliary_form': parsed.comparison_left_auxiliary_form,
        'comparison_right_auxiliary_field': parsed.comparison_right_auxiliary_field,
        'comparison_right_auxiliary_visit': parsed.comparison_right_auxiliary_visit,
        'comparison_right_auxiliary_form': parsed.comparison_right_auxiliary_form,
        'comparison_value': parsed.comparison_value,
        'comparison_upper_value': parsed.comparison_upper_value,
        'comparison_time_unit': parsed.comparison_time_unit,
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
    elif parsed.check_type == 'LAB':
        rule.update(_build_lab_rule(parsed, query_desc))
    elif parsed.check_type == 'COMPARISON':
        rule.update(_build_comparison_placeholder(parsed, query_desc))
    elif parsed.check_type in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        rule.update(_build_activation_rule(parsed, query_desc))
    elif parsed.check_type == 'DERIVED_CALCULATE':
        rule.update(_build_derived_calculation_rule(parsed, query_desc))
    elif parsed.check_type == 'VERIFIED_REBIND':
        rule.update(_build_verified_rebind_rule(parsed, query_desc))
    else:
        rule.update(_build_custom_placeholder(parsed, query_desc))

    # 规则构建函数只负责生成表达式，不能覆盖上游设置的流转门禁。
    if parsed.needs_manual:
        rule['needs_manual'] = True
        rule['manual_reason'] = parsed.manual_reason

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
    clauses = parsed.condition_clauses or []
    has_value_free_condition = any(
        clause.get('operator') in ('NOT_NA', 'IS_NA') for clause in clauses
    )
    if not cond_field or (not cond_val and not has_value_free_condition):
        form_name = parsed.dvp_row.get('form_name') or '未填写表单名'
        raise ValueError(f'表单「{form_name}」无法从质疑描述完整解析条件字段或条件值，无法生成条件表达式')
    return target, cond_field, cond_val


def _build_rule_name(parsed: ParsedCheck, row: dict) -> str:
    form = row.get('form_name', '')
    target = parsed.target_field or '待解析字段'
    if parsed.check_type == 'CONDITIONAL_REQUIRED':
        return f"{form}-{target}条件必填核查"
    if parsed.check_type == 'REQUIRED':
        return f"{form}-{target}必填核查"
    if parsed.check_type == 'INTABLE_ACTIVATION':
        return f"{form}-{target}表内激活"
    if parsed.check_type == 'DYNAMIC_ACTIVATION':
        return f"{form}-{target}动态激活"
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
    clauses = parsed.condition_clauses or []
    if len(clauses) == 1 and clauses[0].get('operator') == 'SITE_CODE_EQUAL':
        condition_exp = f"getSiteCode(#var_code)='{cond_val}'"
    elif len(clauses) == 1 and clauses[0].get('operator') == 'IS_NA':
        condition_exp = f"isNA({cond_field})"
    elif len(clauses) == 1 and clauses[0].get('operator') == 'NOT_NA':
        condition_exp = f"notNA({cond_field})"
    else:
        # 草案展示与 RDMP 实际推送均把 ``||`` 视为同一字段的多值 OR，不能把
        # 分隔符原样显示成一个不存在的枚举值。RDMP AST 仍在 pusher 中按每个
        # 值逐一做 CodeList 映射。
        values = [value.strip() for value in cond_val.split('||') if value.strip()]
        terms = [f"{cond_field}='{value}'" for value in values]
        condition_exp = ' 或 '.join(terms) if terms else f"{cond_field}='{cond_val}'"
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


def _build_comparison_placeholder(parsed: ParsedCheck, query_desc: str) -> dict:
    target = _require_target(parsed)
    if parsed.comparison_operator:
        right = parsed.comparison_right_field or parsed.comparison_value
        return {
            'readable_rule': query_desc,
            'logic_expression': f'对于「{target}」，命中比较条件 {parsed.comparison_operator} {right} 时触发质疑',
            'result_expression': parsed.comparison_operator,
            'condition_expression': '', 'condition_iff': None, 'trigger_mode': 'then',
            'trigger_query': True, 'query_desc': query_desc, 'needs_manual': False,
        }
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
    # CUSTOM 本身就是不可自动构建的结果；字段完全未解析时仍应保留草案并标记
    # 人工处理，不能因为预览阶段调用 _require_target 而中断整批 DVP 解析。
    target = (parsed.target_field or '').strip() or '待解析字段'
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


def _build_verified_rebind_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    """展示来自同项目已验证 AST 的草案；表达式在试运行时重新绑定。"""
    return {
        'readable_rule': query_desc,
        'logic_expression': '已匹配当前项目已验证规则，将在试运行时重新绑定字段路径',
        'result_expression': '已验证表达式重绑定',
        'condition_expression': '',
        'condition_iff': None,
        'trigger_mode': 'then',
        'trigger_query': True,
        'query_desc': query_desc,
        'needs_manual': False,
    }


def _build_derived_calculation_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    if parsed.derived_function == 'BMI' and parsed.derived_input_fields == ['身高', '体重']:
        return {
            'readable_rule': '[BMI] = BMI(身高, 体重)',
            'logic_expression': 'BMI(身高, 体重) → BMI',
            'result_expression': 'bmi(身高, 体重)',
            'condition_expression': '',
            'condition_iff': None,
            'trigger_mode': 'derived',
            'trigger_query': False,
            'query_desc': query_desc,
            'needs_manual': False,
        }
    if parsed.derived_function == 'ARITHMETIC' and parsed.derived_expression:
        formula = _format_derived_expression(parsed.derived_expression)
        return {
            'readable_rule': f'[{parsed.target_field}] = {formula}',
            'logic_expression': f'{formula} → {parsed.target_field}',
            'result_expression': formula,
            'condition_expression': '',
            'condition_iff': None,
            'trigger_mode': 'derived',
            'trigger_query': False,
            'query_desc': query_desc,
            'needs_manual': False,
        }
    return {
        'readable_rule': query_desc,
        'logic_expression': '衍生计算公式待人工确认',
        'result_expression': '<待完善>',
        'condition_expression': '',
        'condition_iff': None,
        'trigger_mode': 'derived',
        'trigger_query': False,
        'query_desc': query_desc,
        'needs_manual': True,
        'manual_reason': '未识别的衍生计算函数或参数',
    }


def _format_derived_expression(tokens: list[dict]) -> str:
    display = []
    for token in tokens:
        if token.get('kind') == 'FIELD':
            display.append(f"[{token.get('value', '')}]")
        elif token.get('kind') == 'FUNCTION':
            args = []
            for argument in token.get('arguments') or []:
                if argument.get('kind') == 'FIELD':
                    args.append(f"[{argument.get('value', '')}]")
                else:
                    args.append(str(argument.get('value') or ''))
            function_name = {
                'FLOOR': 'floor',
                'GET_SCORE': 'getScore',
            }.get(str(token.get('name') or '').upper(), str(token.get('name') or ''))
            display.append(f"{function_name}({', '.join(args)})")
        else:
            display.append(str(token.get('value') or ''))
    return ''.join(display)


def _build_activation_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    target = '、'.join(parsed.activation_targets) or _require_target(parsed)
    clauses = parsed.condition_clauses or [{
        'operator': 'EQUAL', 'field': parsed.condition_field, 'value': parsed.condition_value,
    }]
    condition_parts = []
    for clause in clauses:
        field = str(clause.get('field') or '').strip()
        operator = clause.get('operator') or 'EQUAL'
        value = str(clause.get('value') or '').strip()
        if operator == 'NOT_NA':
            condition_parts.append(f'{field}不为空')
        elif operator == 'INCLUDE':
            condition_parts.append(f"{field}包含'{value}'")
        elif operator == 'NOT_INCLUDE':
            condition_parts.append(f"{field}不包含'{value}'")
        else:
            condition_parts.append(f"{field}='{value}'")
    condition = ' 且 '.join(part for part in condition_parts if part) or f"{parsed.condition_field}='{parsed.condition_value}'"
    if parsed.check_type == 'INTABLE_ACTIVATION':
        action = '激活字段'
    elif parsed.activation_target_type == 'VISIT_FORMS':
        action = '激活访视全部表单'
    elif parsed.activation_target_type == 'VISIT_RANGE_FORMS':
        action = '激活访视范围全部表单'
    elif parsed.activation_target_type == 'ITEM_GROUP':
        action = '激活字段组'
    else:
        action = '激活表单'
    if parsed.activation_excluded_forms:
        target = f'{target}（排除：{"、".join(parsed.activation_excluded_forms)}）'
    return {
        'readable_rule': query_desc,
        'logic_expression': f'当{{{condition}}}时，{action}「{target}」',
        'result_expression': action,
        'condition_expression': condition,
        'condition_iff': None,
        'trigger_mode': 'activation',
        'trigger_query': False,
        'query_desc': query_desc,
        'needs_manual': False,
    }


def _build_lab_rule(parsed: ParsedCheck, query_desc: str) -> dict:
    """构建实验室核查规则，使用 lbIsNormal / notLbIsNormal 临床判定函数。

    从质疑描述中解析：
    - target_field: 检查结果
    - normal_range_field: 正常值范围（优先从括号提取，否则默认 "正常值范围"）
    - condition_field: 临床评估（条件字段）
    - condition_value: 临床评估的期望值（如 "正常" 或 "异常无临床意义||异常有临床意义"）

    判断使用 lbIsNormal 还是 notLbIsNormal：
    - "[检查结果]填写在[正常值范围]内" → lbIsNormal
    - "[检查结果]填写不在[正常值范围]内" → notLbIsNormal
    """
    target = _require_target(parsed)
    query = query_desc or ''
    cond_field = (parsed.condition_field or '').strip()
    cond_val = (parsed.condition_value or '').strip()

    # 函数方向由解析器从“在/不在正常范围”提取。不能再从“异常”字样反推，
    # 因为它也会出现在临床意义的枚举值中。
    use_not_lb = parsed.lab_use_not_lb

    # 优先使用解析出的实际范围字段名；旧记录没有该字段时才兼容原默认值。
    normal_range_field = (parsed.lab_normal_range_field or '').strip() or '正常值范围'

    # 确定函数名
    func_name = 'notLbIsNormal' if use_not_lb else 'lbIsNormal'

    # 构建条件表达式
    # cond_val 可能是 "异常无临床意义||异常有临床意义" 或 "异常无临床意义或异常有临床意义"（多个值）
    values: list[str] = []
    if '||' in cond_val:
        values = [v.strip() for v in cond_val.split('||') if v.strip()]
    elif '或' in cond_val:
        values = [v.strip() for v in cond_val.split('或') if v.strip()]
    else:
        values = [cond_val.strip()] if cond_val.strip() else []

    condition_operator = parsed.lab_condition_operator or 'NOT_EQUAL'
    comparison = '==' if condition_operator == 'EQUAL' else '!='
    connector = ' || ' if condition_operator == 'EQUAL' else ' && '
    if len(values) >= 2:
        cond_parts = [f"{cond_field} {comparison} '{v}'" for v in values]
        condition_exp = connector.join(cond_parts)
    elif len(values) == 1:
        condition_exp = f"{cond_field} {comparison} '{values[0]}'"
    else:
        # 兜底：从质疑描述正则提取
        condition_exp = ''
        c_match = re.search(
            r'\[([^\]]+)\]\s*填写\s*(?:不为|不为)\s*(?:<|&lt;)([^>]+)(?:>|&gt;)',
            query
        )
        if c_match:
            c_field = c_match.group(1).strip()
            c_value = c_match.group(2).strip()
            # 检查是否有第二个值
            c2_match = re.search(r'(?:>|&gt;)\s*或\s*(?:<|&lt;)([^>]+)(?:>|&gt;)', query)
            if c2_match:
                c2_value = c2_match.group(1).strip()
                condition_exp = f"{c_field} != '{c_value}' && {c_field} != '{c2_value}'"
            else:
                condition_exp = f"{c_field} != '{c_value}'"

    # 构建 result_expression
    result_exp = f"{func_name}({target}, {normal_range_field})"

    # 构建 logic_expression
    if condition_exp:
        logic_expression = (
            f"对于「{target}」，当且仅当{{{condition_exp}}}，"
            f"期望{{{result_exp}}}，则触发质疑"
        )
    else:
        logic_expression = (
            f"对于「{target}」，期望{{{result_exp}}}，则触发质疑"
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
    }


def _build_detail_payload(rule: dict, parsed: ParsedCheck) -> dict:
    """生成接近 RDMP createRule 接口的 detail 结构（字段标签级，路径需人工配置）"""
    detail: dict[str, Any] = {
        'scene': 'LOGIC_CHECK',
        'targetObj': {
            'label': parsed.target_field,
            'formName': parsed.target_form or parsed.dvp_row.get('form_name', ''),
            'visit': parsed.target_visit or parsed.dvp_row.get('visit', ''),
            'groupName': parsed.target_group or None,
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
    return detail
