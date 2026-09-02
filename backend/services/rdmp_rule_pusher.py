from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from services.dvp_parser import ParsedCheck

_PARSED_CHECK_FIELDS = set(ParsedCheck.__dataclass_fields__.keys()) - {'dvp_row'}

from services.expression_builder import (
    build_create_rule_payload,
    build_equal_expression,
    build_not_equal_expression,
    build_logic_check_detail,
    build_is_na_expression,
    build_query_expression,
    build_lb_is_normal_expression,
    build_not_lb_is_normal_expression,
    build_not_na_expression,
    build_and_expression,
    build_or_expression,
    build_group_expression,
    build_time_diff_expression,
    build_time_diff_within_a_day_expression,
    build_to_time_stamp_expression,
    build_to_number_expression,
    build_binary_expression,
    build_date_apart_expression,
    build_include_expression,
    build_numeric_comparison_expression,
    build_range_expression,
    build_activation_detail,
)
from services.object_resolver import ObjectResolveError, build_visit_map, resolve_field, resolve_form, resolve_item_group, resolve_forms_in_visit, resolve_forms_in_visit_range
from services.codelist_resolver import CodelistResolveError, resolve_codelist_value_with_grammar
from services.rdmp_client import RdmpApiError, RdmpClient


@dataclass
class PushResult:
    seq: Any = None
    rule_oid: str = ''
    rule_name: str = ''
    check_type: str = ''
    status: str = 'pending'
    message: str = ''
    readable_rule: str = ''
    rdmp_rule_id: Optional[int] = None
    grammar_valid: Optional[bool] = None
    errors: list = field(default_factory=list)


def push_dvp_to_rdmp(
    parsed_checks: list[dict],
    rules: list[dict],
    *,
    base_url: str,
    token: str,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    dry_run: bool = False,
    on_progress=None,
) -> dict:
    """推送已构建的规则草案到 RDMP。

    不再内部重新解析 DVP，直接复用构建阶段已生成的 parsed_checks 和 rules，
    确保 OID 与预览一致，避免重复 OID 问题。
    """
    client = RdmpClient(base_url, token)
    results: list[PushResult] = []
    visit_map = build_visit_map(
        client,
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
    )

    # 本地 OID 去重检测
    seen_oids: dict[str, int] = {}
    for idx, rule in enumerate(rules):
        oid = rule.get('rule_oid', '')
        if oid and oid in seen_oids:
            raise ValueError(
                f'本地检测到重复 OID「{oid}」'
                f'（第 {seen_oids[oid] + 1} 条与第 {idx + 1} 条），请检查 DVP 核查ID是否有重复'
            )
        if oid:
            seen_oids[oid] = idx

    for idx, check in enumerate(parsed_checks):
        draft = rules[idx] if idx < len(rules) else {}
        row = check.get('dvp_row', {})
        result = PushResult(
            seq=row.get('seq'),
            rule_oid=draft.get('rule_oid', ''),
            rule_name=draft.get('rule_name', ''),
            check_type=check.get('check_type', ''),
            readable_rule=draft.get('readable_rule', ''),
        )

        if check.get('needs_manual'):
            result.status = 'skipped'
            result.message = check.get('manual_reason') or draft.get('manual_reason') or '需人工完善'
            results.append(result)
            if on_progress:
                on_progress(idx + 1, len(parsed_checks), result)
            continue

        try:
            push_one_rule(
                client,
                check,
                draft,
                project_id=project_id,
                version_id=version_id,
                snapshot_id=snapshot_id,
                dry_run=dry_run,
                result=result,
                visit_map=visit_map,
            )
        except (ObjectResolveError, RdmpApiError, ValueError) as exc:
            result.status = 'failed'
            result.message = str(exc)
            result.errors.append(str(exc))
        except Exception as exc:
            result.status = 'failed'
            result.message = f'未知错误: {exc}'
            result.errors.append(str(exc))

        results.append(result)
        if on_progress:
            on_progress(idx + 1, len(parsed_checks), result)

    summary = {
        'total': len(results),
        'success': sum(1 for r in results if r.status == 'success'),
        'dry_run_ok': sum(1 for r in results if r.status == 'dry_run_ok'),
        'failed': sum(1 for r in results if r.status == 'failed'),
        'skipped': sum(1 for r in results if r.status == 'skipped'),
    }

    return {
        'summary': summary,
        'dry_run': dry_run,
        'results': [asdict(r) for r in results],
    }


def push_one_rule(
    client: RdmpClient,
    check: dict,
    draft: dict,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    dry_run: bool,
    result: PushResult,
    visit_map: Optional[dict] = None,
) -> None:
    parsed = ParsedCheck(**{k: v for k, v in check.items() if k in _PARSED_CHECK_FIELDS})
    parsed.dvp_row = check.get('dvp_row', {})
    row = parsed.dvp_row

    if parsed.check_type in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        _push_activation_rule(
            client, parsed, draft, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id,
            dry_run=dry_run, result=result, visit_map=visit_map,
        )
        return

    target = resolve_field(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        field_label=parsed.target_field,
        form_name=row.get('form_name', ''),
        visit_name=row.get('visit', ''),
        project_id=project_id,
        visit_map=visit_map,
    )

    result_exp = build_is_na_expression(target)
    condition_exp = None
    iff = None

    # 质疑描述统一取草案中的值，与规则生成时保持一致
    query_desc = draft.get('query_desc', '') or ''
    query_exp = build_query_expression(query_desc)

    iff = None
    condition_exp = None
    if parsed.check_type == 'CONDITIONAL_REQUIRED':
        clauses = parsed.condition_clauses or [{
            'operator': 'EQUAL', 'field': parsed.condition_field,
            'value': parsed.condition_value,
        }]
        condition_terms = []
        for clause in clauses:
            cond = resolve_field(
                client,
                snapshot_id=snapshot_id,
                version_id=version_id,
                field_label=clause.get('field', ''),
                form_name=clause.get('form') or row.get('form_name', ''),
                group_name=clause.get('group', ''),
                visit_name=clause.get('visit') or row.get('visit', ''),
                project_id=project_id,
                visit_map=visit_map,
            )
            operator = clause.get('operator', 'EQUAL')
            if operator not in ('EQUAL', 'NOT_NA', 'INCLUDE', 'NOT_INCLUDE'):
                raise ValueError(f'不支持的条件操作符: {operator}')
            if operator == 'NOT_NA':
                condition_terms.append(build_not_na_expression(cond))
                continue

            raw_values = [value.strip() for value in str(clause.get('value') or '').split('||') if value.strip()]
            if not raw_values:
                raise ValueError(f'条件字段「{clause.get("field", "")}」缺少条件值')
            mapped_values = []
            for raw_value in raw_values:
                def _make_detail_for_value(value: str) -> dict:
                    term = (
                        build_include_expression(cond, value, negate=operator == 'NOT_INCLUDE')
                        if operator in ('INCLUDE', 'NOT_INCLUDE')
                        else build_equal_expression(cond, f"'{value}'")
                    )
                    return build_logic_check_detail(
                        target_obj=target, result_exp=result_exp, query_exp=query_exp,
                        condition_exp=term, iff=False,
                    )
                try:
                    mapped_value, mapping_note = resolve_codelist_value_with_grammar(
                        client, field_selector=cond, display_value=raw_value,
                        make_detail_for_value=_make_detail_for_value,
                    )
                    mapped_values.append(mapped_value)
                    if mapping_note:
                        result.message = (result.message + '；' if result.message else '') + mapping_note
                except CodelistResolveError as cle:
                    mapped_values.append(raw_value)
                    result.message = (result.message + '；' if result.message else '') + f'CodeList 编码映射失败，回退原始值: {cle}'
            if operator in ('INCLUDE', 'NOT_INCLUDE'):
                term = build_or_expression([
                    build_include_expression(cond, value, negate=operator == 'NOT_INCLUDE') for value in mapped_values
                ])
            else:
                term = build_or_expression([
                    build_equal_expression(cond, f"'{value}'") for value in mapped_values
                ])
            # 多值 OR 与其他 AND 条件组合时，必须显式分组；否则会变成
            # A=1 OR A=2 AND B=3，语义不同于 (A=1 OR A=2) AND B=3。
            if len(mapped_values) > 1 and len(clauses) > 1:
                term = build_group_expression(term)
            condition_terms.append(term)
        condition_exp = build_and_expression(condition_terms)
        iff = False

    elif parsed.check_type == 'LAB':
        # 实验室核查：使用 lbIsNormal / notLbIsNormal 临床判定函数
        # 1. 检查结果字段已经在分支入口解析为 target，不能再次按名称查询，
        # 否则同名字段在不同重复结构中可能得到不同 selector。
        inspect_result = target
        # 2. 解析正常值范围字段
        normal_range = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            field_label=(parsed.lab_normal_range_field or '').strip() or '正常值范围',
            form_name=row.get('form_name', ''),
            visit_name=row.get('visit', ''),
            project_id=project_id,
            visit_map=visit_map,
        )
        # 3. 判断使用 lbIsNormal 还是 notLbIsNormal
        draft_result = draft.get('result_expression', '')
        use_not_lb = 'notLbIsNormal' in draft_result
        if use_not_lb:
            result_exp = build_not_lb_is_normal_expression(inspect_result, normal_range)
        else:
            result_exp = build_lb_is_normal_expression(inspect_result, normal_range)

        # 4. 解析临床评估字段 + 构建条件表达式
        if parsed.condition_field:
            clinical_field = resolve_field(
                client,
                snapshot_id=snapshot_id,
                version_id=version_id,
                field_label=parsed.condition_field,
                form_name=row.get('form_name', ''),
                visit_name=row.get('visit', ''),
                project_id=project_id,
                visit_map=visit_map,
            )
            cond_val = parsed.condition_value or ''
            # 条件值是"不为"的关系（!=）
            if '||' in cond_val:
                # 多个值：临床评估 != '值1' && != '值2' && ...；不能截断为前两个。
                values = [v.strip() for v in cond_val.split('||') if v.strip()]
                condition_exp = build_and_expression([
                    build_not_equal_expression(clinical_field, f"'{value}'") for value in values
                ])
            else:
                condition_exp = build_not_equal_expression(clinical_field, f"'{cond_val}'")
            iff = True
        else:
            condition_exp = None
            iff = None

    elif parsed.check_type == 'COMPARISON':
        operator = parsed.comparison_operator
        if operator in ('FIELD_EQUAL', 'FIELD_NOT_EQUAL', 'FIELD_GREATER_THAN', 'FIELD_LESS_THAN'):
            reference = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            result_exp = build_binary_expression(
                [target], {
                    'FIELD_EQUAL': 'EQUAL',
                    'FIELD_NOT_EQUAL': 'NOT_EQUAL',
                    'FIELD_GREATER_THAN': 'GT',
                    'FIELD_LESS_THAN': 'LT',
                }[operator], [reference],
            )
            condition_exp = build_and_expression([build_not_na_expression(target), build_not_na_expression(reference)])
            iff = False
        elif operator in ('DATE_BEFORE_FIELD', 'DATE_AFTER_FIELD', 'DATE_BEFORE_FIELD_OFFSET', 'DATE_AFTER_FIELD_OFFSET', 'DATE_NOT_SAME_DAY', 'DATE_APART_GT', 'DATE_APART_LT', 'DATE_APART_OUTSIDE_RANGE'):
            reference = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            if operator in ('DATE_APART_GT', 'DATE_APART_LT'):
                result_exp = build_date_apart_expression(target, reference)
                result_exp += [{
                    'type': 'SYMBOL',
                    'subType': 'GREATER_THAN' if operator == 'DATE_APART_GT' else 'LESS_THAN',
                    'code': '>' if operator == 'DATE_APART_GT' else '<',
                }, {'type': 'INPUT', 'content': parsed.comparison_value}]
            elif operator == 'DATE_APART_OUTSIDE_RANGE':
                result_exp = build_or_expression([
                    build_date_apart_expression(target, reference) + [
                        {'type': 'SYMBOL', 'subType': 'LESS_THAN', 'code': '<'},
                        {'type': 'INPUT', 'content': parsed.comparison_value},
                    ],
                    build_date_apart_expression(target, reference) + [
                        {'type': 'SYMBOL', 'subType': 'GREATER_THAN', 'code': '>'},
                        {'type': 'INPUT', 'content': parsed.comparison_upper_value},
                    ],
                ])
            elif operator == 'DATE_NOT_SAME_DAY':
                result_exp = build_date_apart_expression(target, reference) + [
                    {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='},
                    {'type': 'INPUT', 'content': '0'},
                ]
            else:
                result_exp = build_time_diff_expression(target, reference)
                before = operator in ('DATE_BEFORE_FIELD', 'DATE_BEFORE_FIELD_OFFSET')
                result_exp += [
                    {'type': 'SYMBOL', 'subType': 'LESS_THAN' if before else 'GREATER_THAN', 'code': '<' if before else '>'},
                    {'type': 'INPUT', 'content': parsed.comparison_value if operator.endswith('_OFFSET') else '0'},
                ]
            condition_exp = build_and_expression([build_not_na_expression(target), build_not_na_expression(reference)])
            iff = False
        elif operator in ('NUMBER_GT', 'NUMBER_LT'):
            result_exp = build_numeric_comparison_expression(target, 'GT' if operator == 'NUMBER_GT' else 'LT', parsed.comparison_value)
            condition_exp = build_not_na_expression(target)
            iff = False
        elif operator in ('FIELD_EQUAL_VALUE', 'FIELD_NOT_EQUAL_VALUE'):
            values = [value.strip() for value in str(parsed.comparison_value or '').split('||') if value.strip()]
            if not values:
                raise ValueError('单字段取值核查缺少比较值')
            value_terms = [
                build_not_equal_expression(target, f"'{value}'")
                if operator == 'FIELD_NOT_EQUAL_VALUE' else build_equal_expression(target, f"'{value}'")
                for value in values
            ]
            # A 不为 X 或 Y 代表 A!=X && A!=Y；A 为 X 或 Y 则 A==X || A==Y。
            result_exp = build_and_expression(value_terms) if operator == 'FIELD_NOT_EQUAL_VALUE' else build_or_expression(value_terms)
            condition_exp = build_not_na_expression(target)
            iff = False
        elif operator == 'VALUE_COMBINATION_EQUAL':
            # 解析器仅在每个字段均明确属于当前 DVP 行表单时生成此类型。前置
            # 字段取值全部满足、目标字段取值命中时才触发质疑。
            clauses = parsed.condition_clauses or []
            if not clauses:
                raise ValueError('多字段取值组合缺少前置条件')
            condition_terms = []
            for clause in clauses:
                condition = resolve_field(
                    client, snapshot_id=snapshot_id, version_id=version_id,
                    field_label=clause.get('field', ''), form_name=row.get('form_name', ''),
                    visit_name=row.get('visit', ''), project_id=project_id, visit_map=visit_map,
                )
                values = [value.strip() for value in str(clause.get('value') or '').split('||') if value.strip()]
                if clause.get('operator') != 'EQUAL' or not values:
                    raise ValueError('多字段取值组合含不支持的条件')
                mapped_values = []
                for raw_value in values:
                    def _make_detail_for_value(value: str) -> dict:
                        return build_logic_check_detail(
                            target_obj=target,
                            result_exp=build_is_na_expression(target),
                            query_exp=query_exp,
                            condition_exp=build_equal_expression(condition, f"'{value}'"),
                            iff=False,
                        )
                    try:
                        mapped_value, mapping_note = resolve_codelist_value_with_grammar(
                            client, field_selector=condition, display_value=raw_value,
                            make_detail_for_value=_make_detail_for_value,
                        )
                        mapped_values.append(mapped_value)
                        if mapping_note:
                            result.message = (result.message + '；' if result.message else '') + mapping_note
                    except CodelistResolveError as cle:
                        mapped_values.append(raw_value)
                        result.message = (result.message + '；' if result.message else '') + f'CodeList 编码映射失败，回退原始值: {cle}'
                condition_terms.append(build_or_expression([
                    build_equal_expression(condition, f"'{value}'") for value in mapped_values
                ]))
            target_values = [value.strip() for value in str(parsed.comparison_value or '').split('||') if value.strip()]
            if not target_values:
                raise ValueError('多字段取值组合缺少目标值')
            mapped_target_values = []
            for raw_value in target_values:
                def _make_detail_for_value(value: str) -> dict:
                    return build_logic_check_detail(
                        target_obj=target,
                        result_exp=build_equal_expression(target, f"'{value}'"),
                        query_exp=query_exp,
                        condition_exp=build_not_na_expression(target),
                        iff=False,
                    )
                try:
                    mapped_value, mapping_note = resolve_codelist_value_with_grammar(
                        client, field_selector=target, display_value=raw_value,
                        make_detail_for_value=_make_detail_for_value,
                    )
                    mapped_target_values.append(mapped_value)
                    if mapping_note:
                        result.message = (result.message + '；' if result.message else '') + mapping_note
                except CodelistResolveError as cle:
                    mapped_target_values.append(raw_value)
                    result.message = (result.message + '；' if result.message else '') + f'CodeList 编码映射失败，回退原始值: {cle}'
            result_exp = build_or_expression([
                build_equal_expression(target, f"'{value}'") for value in mapped_target_values
            ])
            condition_exp = build_and_expression(condition_terms)
            iff = False
        elif operator in ('TIME_WITHIN_DAY_BEFORE', 'TIME_WITHIN_DAY_AFTER'):
            reference = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            result_exp = build_binary_expression(
                build_time_diff_within_a_day_expression(target, reference),
                'LT' if operator == 'TIME_WITHIN_DAY_BEFORE' else 'GT',
                [{'type': 'INPUT', 'content': '0'}],
            )
            condition_exp = build_and_expression([build_not_na_expression(target), build_not_na_expression(reference)])
            iff = False
        elif operator in ('DATETIME_BEFORE', 'DATETIME_AFTER'):
            left_date = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_left_auxiliary_field,
                form_name=parsed.comparison_left_auxiliary_form or row.get('form_name', ''),
                visit_name=parsed.comparison_left_auxiliary_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            right_time = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            right_date = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_auxiliary_field,
                form_name=parsed.comparison_right_auxiliary_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_auxiliary_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            result_exp = build_binary_expression(
                build_to_time_stamp_expression(left_date, target),
                'LT' if operator == 'DATETIME_BEFORE' else 'GT',
                build_to_time_stamp_expression(right_date, right_time),
            )
            condition_exp = build_and_expression([
                build_not_na_expression(left_date), build_not_na_expression(target),
                build_not_na_expression(right_date), build_not_na_expression(right_time),
            ])
            iff = False
        elif operator == 'NUMBER_DIFFERENCE_NOT_EQUAL':
            minuend = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            subtrahend = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_auxiliary_field,
                form_name=parsed.comparison_right_auxiliary_form or row.get('form_name', ''),
                visit_name=parsed.comparison_right_auxiliary_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            result_exp = build_binary_expression(
                [target], 'NOT_EQUAL', build_binary_expression(
                    build_to_number_expression(minuend), 'MINUS', build_to_number_expression(subtrahend),
                ),
            )
            condition_exp = build_and_expression([
                build_not_na_expression(target), build_not_na_expression(minuend), build_not_na_expression(subtrahend),
            ])
            iff = False
        elif operator == 'NUMBER_OUTSIDE_RANGE':
            result_exp = build_or_expression([
                build_numeric_comparison_expression(target, 'LT', parsed.comparison_value),
                build_numeric_comparison_expression(target, 'GT', parsed.comparison_upper_value),
            ])
            condition_exp = build_not_na_expression(target)
            iff = False
        elif operator == 'NUMBER_IN_RANGE':
            result_exp = build_range_expression(target, parsed.comparison_value, parsed.comparison_upper_value)
            condition_exp = build_not_na_expression(target)
            iff = False
        elif operator in ('INCLUDE', 'NOT_INCLUDE'):
            mapped_value = parsed.comparison_value

            def _make_detail_for_value(value: str) -> dict:
                return build_logic_check_detail(
                    target_obj=target,
                    result_exp=build_include_expression(target, value, negate=operator == 'NOT_INCLUDE'),
                    query_exp=query_exp,
                    condition_exp=None,
                    iff=None,
                )

            try:
                mapped_value, mapping_note = resolve_codelist_value_with_grammar(
                    client,
                    field_selector=target,
                    display_value=parsed.comparison_value,
                    make_detail_for_value=_make_detail_for_value,
                )
                if mapping_note:
                    result.message = (result.message + '；' if result.message else '') + mapping_note
            except CodelistResolveError as cle:
                result.message = (result.message + '；' if result.message else '') + f'CodeList 编码映射失败，回退原始值: {cle}'
            result_exp = build_include_expression(target, mapped_value, negate=operator == 'NOT_INCLUDE')
            condition_exp = build_not_na_expression(target)
            iff = False
        else:
            raise ValueError('该比较规则写法暂不支持自动构建')

    detail = build_logic_check_detail(
        target_obj=target,
        result_exp=result_exp,
        query_exp=query_exp,
        condition_exp=condition_exp,
        iff=iff,
    )

    grammar = client.grammar_check(detail)
    grammar_data = grammar.get('data') or {}
    result.grammar_valid = grammar_data.get('validOrNot')

    if not result.grammar_valid:
        result.status = 'failed'
        result.message = grammar_data.get('completeSentence') or '语法校验未通过'
        return

    if dry_run:
        result.status = 'dry_run_ok'
        result.message = '语法校验通过（试运行，未创建）'
        return

    oid = draft.get('rule_oid') or ''
    # OID 已在构建阶段生成（表单OID_序号 或 核查ID），直接使用
    # 仅当 OID 异常缺失时才让 RDMP 生成
    if not oid:
        try:
            oid = client.generate_rule_oid()
        except RdmpApiError:
            oid = f"DVP_{row.get('seq', '001')}"

    payload = build_create_rule_payload(
        oid=oid,
        name=draft.get('rule_name', ''),
        desc=draft.get('rule_desc', ''),
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
        detail=detail,
    )

    create_resp = client.create_rule(payload)
    result.status = 'success'
    result.rule_oid = oid
    base_msg = '已创建到 RDMP 规则列表'
    result.message = '已创建到 RDMP 规则列表'
    if create_resp.get('data') is True:
        result.rdmp_rule_id = None


def _push_activation_rule(
    client: RdmpClient, parsed: ParsedCheck, draft: dict, *, project_id: int, version_id: int,
    snapshot_id: int, dry_run: bool, result: PushResult, visit_map: Optional[dict],
) -> None:
    """构建单条件等值激活规则。复杂条件不会在这里猜测或降级。"""
    row = parsed.dvp_row
    clauses = parsed.condition_clauses or [{'operator': 'EQUAL', 'field': parsed.condition_field, 'value': parsed.condition_value}]
    condition_selectors = []
    condition_terms = []
    for clause in clauses:
        condition = resolve_field(
            client, snapshot_id=snapshot_id, version_id=version_id, field_label=clause.get('field', ''),
            form_name=clause.get('form') or row.get('form_name', ''), visit_name=clause.get('visit') or row.get('visit', ''),
            group_name=clause.get('group', ''),
            project_id=project_id, visit_map=visit_map,
        )
        condition_selectors.append(condition)
        operator = clause.get('operator', 'EQUAL')
        if operator == 'NOT_NA':
            condition_terms.append(build_not_na_expression(condition))
            continue
        values = [value.strip() for value in str(clause.get('value') or '').split('||') if value.strip()]
        if not values or operator not in ('EQUAL', 'INCLUDE', 'NOT_INCLUDE'):
            raise ValueError(f'激活规则不支持的条件操作符或条件值: {operator}')
        terms = [
            build_include_expression(condition, value, negate=operator == 'NOT_INCLUDE')
            if operator in ('INCLUDE', 'NOT_INCLUDE') else build_equal_expression(condition, f"'{value}'")
            for value in values
        ]
        term = build_or_expression(terms)
        if len(terms) > 1 and len(clauses) > 1:
            term = build_group_expression(term)
        condition_terms.append(term)
    condition_exp = build_and_expression(condition_terms)
    if parsed.check_type == 'INTABLE_ACTIVATION':
        target_fields = parsed.activation_targets or [parsed.target_field]
        target_visits = parsed.activation_target_visits or [''] * len(target_fields)
        target_forms = parsed.activation_target_forms or [''] * len(target_fields)
        target_groups = parsed.activation_target_groups or [''] * len(target_fields)
        targets = [resolve_field(
            client, snapshot_id=snapshot_id, version_id=version_id, field_label=field,
            form_name=form or row.get('form_name', ''), group_name=group,
            visit_name=visit or row.get('visit', ''), project_id=project_id, visit_map=visit_map,
        ) for field, visit, form, group in zip(target_fields, target_visits, target_forms, target_groups)]
        target_objs = [{'entry': 1, 'selectObj': target, 'frontStyle': 1} for target in targets] + [
            {'entry': 1, 'selectObj': condition, 'frontStyle': 1} for condition in condition_selectors
        ]
    else:
        target_names = parsed.activation_targets or [parsed.target_field]
        target_visits = parsed.activation_target_visits or [''] * len(target_names)
        target_forms = parsed.activation_target_forms or [''] * len(target_names)
        if parsed.activation_target_type == 'VISIT_FORMS':
            targets = []
            for visit in target_visits:
                targets.extend(resolve_forms_in_visit(
                    client, snapshot_id=snapshot_id, version_id=version_id,
                    visit_name=visit, project_id=project_id, visit_map=visit_map,
                ))
            targets = _exclude_activation_forms(targets, parsed.activation_excluded_forms)
        elif parsed.activation_target_type == 'VISIT_RANGE_FORMS':
            if len(target_visits) != 2:
                raise ValueError('访视范围激活缺少起止访视')
            targets = resolve_forms_in_visit_range(
                client, snapshot_id=snapshot_id, version_id=version_id,
                start_visit=target_visits[0], end_visit=target_visits[1], project_id=project_id,
            )
        elif parsed.activation_target_type == 'ITEM_GROUP':
            targets = [resolve_item_group(
                client, snapshot_id=snapshot_id, version_id=version_id, group_name=group,
                form_name=form or row.get('form_name', ''), visit_name=visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            ) for group, form, visit in zip(target_names, target_forms, target_visits)]
        else:
            targets = [resolve_form(
                client, snapshot_id=snapshot_id, version_id=version_id, form_name=form,
                visit_name=visit or row.get('visit', ''), project_id=project_id, visit_map=visit_map,
            ) for form, visit in zip(target_names, target_visits)]
        target_objs = [{'entry': 1, 'selectObj': target, 'frontStyle': 2} for target in targets]

    detail = build_activation_detail(scene=parsed.check_type, target_objs=target_objs, condition_exp=condition_exp)
    grammar_data = (client.grammar_check(detail).get('data') or {})
    result.grammar_valid = grammar_data.get('validOrNot')
    if not result.grammar_valid:
        result.status = 'failed'
        result.message = grammar_data.get('completeSentence') or '激活规则语法校验未通过'
        return
    if dry_run:
        result.status = 'dry_run_ok'
        result.message = '激活规则语法校验通过（试运行，未创建）'
        return
    oid = draft.get('rule_oid') or client.generate_rule_oid()
    payload = build_create_rule_payload(
        oid=oid, name=draft.get('rule_name', ''), desc=draft.get('rule_desc', ''), project_id=project_id,
        version_id=version_id, snapshot_id=snapshot_id, detail=detail,
    )
    client.create_rule(payload)
    result.status = 'success'
    result.rule_oid = oid
    result.message = '已创建到 RDMP 规则列表'


def _exclude_activation_forms(targets: list[dict], excluded_forms: list[str]) -> list[dict]:
    """按明确名称排除批量目标；未命中即报错，避免静默扩大激活范围。"""
    excluded = {name.strip() for name in excluded_forms if name and name.strip()}
    if not excluded:
        return targets
    matched = set()
    kept = []
    for target in targets:
        nodes = ((target.get('selector') or {}).get('list') or [])
        form_name = (nodes[-1].get('cnName') or '').strip() if nodes else ''
        if form_name in excluded:
            matched.add(form_name)
        else:
            kept.append(target)
    missing = excluded - matched
    if missing:
        raise ValueError(f'批量激活的排除表单未在目标访视中找到：{"、".join(sorted(missing))}')
    if not kept:
        raise ValueError('批量激活排除了全部目标表单，请检查 DVP 配置')
    return kept
