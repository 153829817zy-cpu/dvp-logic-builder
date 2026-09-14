from dataclasses import dataclass, field, asdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import time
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
    build_not_time_serial_expression,
    build_time_diff_within_a_day_expression,
    build_to_time_stamp_expression,
    build_to_number_expression,
    build_binary_expression,
    build_date_apart_expression,
    build_include_expression,
    build_numeric_comparison_expression,
    build_range_expression,
    build_get_site_code_equals_expression,
    build_activation_detail,
    build_arithmetic_expression,
    build_bmi_expression,
    build_derived_calculate_detail,
)
from services.object_resolver import ObjectResolveError, apply_relative_selector_template, bind_to_target_instance, build_visit_map, resolve_field, resolve_form, resolve_item_group, resolve_forms_in_visit, resolve_forms_in_visit_range
from services.codelist_resolver import CodelistResolveError, resolve_codelist_value_with_grammar
from services.rdmp_client import RdmpApiError, RdmpAuthenticationError, RdmpClient
from services.rule_selector_hints import condition_hint, hint_matches_draft, lookup_rule_selector_hint
from services.visit_scope import scope_from_selector_path
from services.project_semantic_mapping import map_field_reference
from services.rule_ast_binding import build_current_project_bindings
from services.rule_ast_compiler import compile_supported_rule, is_rebindable_logic_check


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
    on_status=None,
    selector_hints: Optional[dict[str, dict]] = None,
) -> dict:
    """推送已构建的规则草案到 RDMP。

    不再内部重新解析 DVP，直接复用构建阶段已生成的 parsed_checks 和 rules，
    确保 OID 与预览一致，避免重复 OID 问题。
    """
    # 试运行为交互式操作；单个 RDMP 请求不能无限占用整个 503 条队列。
    def report_status(stage: str, message: str, *, index: Optional[int] = None, check: Optional[dict] = None):
        if not on_status:
            return
        row = (check or {}).get('dvp_row', {})
        on_status(stage, message, {
            'index': index,
            'seq': row.get('seq'),
            'rule_oid': (check or {}).get('rule_oid', ''),
            'rule_name': (check or {}).get('rule_name', ''),
            'check_type': (check or {}).get('check_type', ''),
        })

    client = RdmpClient(base_url, token, timeout=20)
    results_by_index: list[Optional[PushResult]] = [None] * len(parsed_checks)
    report_status('auth', '正在验证 RDMP 登录状态…')
    # 必须在 503 条规则之前快速失败；build_visit_map 对部分接口异常会降级为空映射，
    # 不适合作为登录态依据。
    client.get_project_basic(project_id)
    report_status('auth_ok', 'RDMP 登录状态有效，正在读取项目结构…')
    report_status('prepare', '正在读取 RDMP 访视、表单和字段结构…')
    visit_map = build_visit_map(
        client,
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
    )
    report_status('ready', f'RDMP 结构读取完成，准备逐条{ "试运行" if dry_run else "创建" }规则。')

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

    def process_one(idx: int, check: dict) -> tuple[int, PushResult]:
        draft = rules[idx] if idx < len(rules) else {}
        check = {**check, 'rule_oid': draft.get('rule_oid', ''), 'rule_name': draft.get('rule_name', '')}
        report_status(
            'running',
            f'正在{ "试运行" if dry_run else "创建" }第 {idx + 1}/{len(parsed_checks)} 条规则…',
            index=idx + 1,
            check=check,
        )
        row = check.get('dvp_row', {})
        result = PushResult(
            seq=row.get('seq'),
            rule_oid=draft.get('rule_oid', ''),
            rule_name=draft.get('rule_name', ''),
            check_type=check.get('check_type', ''),
            readable_rule=draft.get('readable_rule', ''),
        )

        source_oid = str(
            row.get('source_check_id') or draft.get('original_rule_oid')
            or row.get('check_id') or draft.get('rule_oid') or ''
        )
        rule_hint = lookup_rule_selector_hint(
            selector_hints, source_oid, draft.get('query_desc') or draft.get('rule_desc') or '',
        )

        if check.get('needs_manual'):
            result.status = 'skipped'
            result.message = check.get('manual_reason') or draft.get('manual_reason') or '需人工完善'
            return idx, result

        for attempt in range(2):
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
                    rule_hint=rule_hint,
                )
                return idx, result
            except RdmpAuthenticationError as exc:
                # 运行中 Token 再次失效时立即结束当前条目；下一次启动会先做鉴权预检。
                result.status = 'failed'
                result.message = str(exc)
                result.errors.append(str(exc))
                return idx, result
            except RdmpApiError as exc:
                retryable = exc.status_code in (0, 408, 425, 429, 500, 502, 503, 504)
                if retryable and attempt == 0:
                    report_status('retrying', f'第 {idx + 1} 条 RDMP 请求异常，正在重试一次…', index=idx + 1, check=check)
                    time.sleep(0.5)
                    continue
                result.status = 'failed'
                result.message = str(exc)
                result.errors.append(str(exc))
                return idx, result
            except (ObjectResolveError, ValueError) as exc:
                result.status = 'failed'
                result.message = str(exc)
                result.errors.append(str(exc))
                return idx, result
            except Exception as exc:
                result.status = 'failed'
                result.message = f'未知错误: {exc}'
                result.errors.append(str(exc))
                return idx, result

        # 防御性回退：上面的路径均会 return，避免未初始化结果进入统计。
        result.status = 'failed'
        result.message = 'RDMP 试运行未返回结果'
        result.errors.append(result.message)
        return idx, result

    completed = 0

    def collect(index: int, result: PushResult):
        nonlocal completed
        results_by_index[index] = result
        completed += 1
        if on_progress:
            on_progress(completed, len(parsed_checks), result)

    if dry_run:
        # 试运行不写入 RDMP，可安全地以小并发预检；共享同一次运行的对象缓存。
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix='rdmp-dry-run') as executor:
            futures = [executor.submit(process_one, idx, check) for idx, check in enumerate(parsed_checks)]
            for future in as_completed(futures):
                index, result = future.result()
                collect(index, result)
    else:
        # 正式创建保持串行，规避 RDMP 并发写入引发的规则顺序和上下文问题。
        for idx, check in enumerate(parsed_checks):
            index, result = process_one(idx, check)
            collect(index, result)

    results = [result for result in results_by_index if result is not None]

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
    rule_hint: Optional[dict] = None,
) -> None:
    parsed = ParsedCheck(**{k: v for k, v in check.items() if k in _PARSED_CHECK_FIELDS})
    parsed.dvp_row = check.get('dvp_row', {})
    row = parsed.dvp_row

    if parsed.check_type == 'VERIFIED_REBIND':
        _push_verified_rebind_rule(
            client, parsed, draft, project_id=project_id, version_id=version_id,
            snapshot_id=snapshot_id, dry_run=dry_run, result=result, visit_map=visit_map,
        )
        return

    # 显式目标路径优先于 DVP 当前行。后续同上下文条件和 LAB 伴随字段也必须
    # 沿用这组有效值，不能悄悄退回到当前行的访视/表单。
    target_visit = parsed.target_visit or row.get('visit', '')
    target_form = parsed.target_form or row.get('form_name', '')
    target_scope = str(row.get('visit_scope') or '') if target_visit == row.get('visit', '') else ''
    target_form_oid = (
        str(row.get('form_oid') or '')
        if target_form == row.get('form_name', '') else ''
    )
    target_mapping = map_field_reference(
        project_id=project_id,
        form_name=target_form,
        field_label=parsed.target_field,
        comparison_operator=parsed.comparison_operator,
    )
    target_form = target_mapping.form_name
    target_field = target_mapping.field_label

    if parsed.check_type in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        _push_activation_rule(
            client, parsed, draft, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id,
            dry_run=dry_run, result=result, visit_map=visit_map,
        )
        return
    if parsed.check_type == 'DERIVED_CALCULATE':
        _push_derived_calculation_rule(
            client, parsed, draft, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id,
            dry_run=dry_run, result=result, visit_map=visit_map,
        )
        return

    target = resolve_field(
        client,
        snapshot_id=snapshot_id,
        version_id=version_id,
        field_label=target_field,
        form_name=target_form,
        group_name=parsed.target_group or '',
        visit_name=target_visit,
        project_id=project_id,
        visit_map=visit_map,
        prefer_codelist=(
            False if parsed.check_type == 'CONDITIONAL_REQUIRED' else
            True if parsed.check_type == 'REQUIRED' or parsed.comparison_operator in {
                'FIELD_EQUAL_VALUE', 'FIELD_NOT_EQUAL_VALUE', 'INCLUDE', 'NOT_INCLUDE',
            } else None
        ),
        allow_lab_singleton_all_visits=(
            str(row.get('form_oid_source') or '') == 'COMPOSITE_LAB_FORM'
        ),
        **_hint_kwargs(
            (rule_hint or {}).get('target'),
            fallback_scope=target_scope,
            fallback_form_oid=target_form_oid,
        ),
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
        for clause_index, clause in enumerate(clauses):
            clause_hint = condition_hint(rule_hint, clause_index)
            operator = clause.get('operator', 'EQUAL')
            if operator == 'SITE_CODE_EQUAL':
                condition_terms.append(build_get_site_code_equals_expression(clause.get('value', '')))
                continue
            clause_visit = clause.get('visit') or target_visit
            clause_form = clause.get('form') or target_form
            same_visit = clause_visit == target_visit
            same_form = clause_form == target_form
            cond = resolve_field(
                client,
                snapshot_id=snapshot_id,
                version_id=version_id,
                field_label=clause.get('field', ''),
                form_name=clause_form,
                group_name=clause.get('group', ''),
                visit_name=clause_visit,
                project_id=project_id,
                visit_map=visit_map,
                context_target=target if same_visit and same_form else None,
                prefer_codelist=True if clause.get('value') else None,
                allow_lab_singleton_all_visits=(
                    same_visit and same_form
                    and str(row.get('form_oid_source') or '') == 'COMPOSITE_LAB_FORM'
                ),
                **_hint_kwargs(
                    clause_hint,
                    fallback_scope=target_scope if same_visit else '',
                    fallback_form_oid=target_form_oid if same_form else '',
                ),
            )
            cond = apply_relative_selector_template(
                cond, str((clause_hint or {}).get('path') or ''),
            )
            if same_visit and not clause_hint:
                cond = bind_to_target_instance(cond, target)
            if operator not in ('EQUAL', 'NOT_NA', 'IS_NA', 'INCLUDE', 'NOT_INCLUDE'):
                raise ValueError(f'不支持的条件操作符: {operator}')
            if operator == 'NOT_NA':
                condition_terms.append(build_not_na_expression(cond))
                continue
            if operator == 'IS_NA':
                condition_terms.append(build_is_na_expression(cond))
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
            form_name=target_form,
            form_oid=target_form_oid,
            context_target=target,
            require_context_group=True,
            visit_scope=target_scope,
            visit_name=target_visit,
            project_id=project_id,
            visit_map=visit_map,
        )
        normal_range = bind_to_target_instance(normal_range, target)
        # 3. 函数方向由已解析的“在/不在正常范围”决定；不能依据质疑文字里的
        # “异常”二字判断，因为它可能只是临床意义的枚举值。
        draft_result = draft.get('result_expression', '')
        use_not_lb = parsed.lab_use_not_lb or 'notLbIsNormal' in draft_result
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
                form_name=target_form,
                form_oid=target_form_oid,
                context_target=target,
                require_context_group=True,
                visit_scope=target_scope,
                visit_name=target_visit,
                project_id=project_id,
                visit_map=visit_map,
            )
            clinical_field = bind_to_target_instance(clinical_field, target)
            cond_val = parsed.condition_value or ''
            values = [value.strip() for value in cond_val.split('||') if value.strip()]
            if not values:
                raise ValueError('实验室临床意义缺少条件值')
            if parsed.lab_condition_operator == 'EQUAL':
                # JSON 中条件表达式可使用 EQUAL；多个“填写为”值表示任一值命中。
                condition_exp = build_or_expression([
                    build_equal_expression(clinical_field, f"'{value}'") for value in values
                ])
            else:
                # 多个“不为”值必须同时成立，不能误用 OR。
                condition_exp = build_and_expression([
                    build_not_equal_expression(clinical_field, f"'{value}'") for value in values
                ])
            iff = True
        else:
            condition_exp = None
            iff = None

    elif parsed.check_type == 'COMPARISON':
        operator = parsed.comparison_operator
        if operator in (
            'FIELD_EQUAL', 'FIELD_NOT_EQUAL', 'FIELD_GREATER_THAN', 'FIELD_LESS_THAN',
            'FIELD_GREATER_THAN_OR_EQUAL', 'FIELD_LESS_THAN_OR_EQUAL',
        ):
            reference = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                group_name=parsed.comparison_right_group or '',
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            result_exp = build_binary_expression(
                [target], {
                    'FIELD_EQUAL': 'EQUAL',
                    'FIELD_NOT_EQUAL': 'NOT_EQUAL',
                    'FIELD_GREATER_THAN': 'GT',
                    'FIELD_LESS_THAN': 'LT',
                    'FIELD_GREATER_THAN_OR_EQUAL': 'GTE',
                    'FIELD_LESS_THAN_OR_EQUAL': 'LTE',
                }[operator], [reference],
            )
            condition_exp = build_and_expression([build_not_na_expression(target), build_not_na_expression(reference)])
            iff = False
        elif operator in ('DATE_BEFORE_FIELD', 'DATE_AFTER_FIELD', 'DATE_BEFORE_FIELD_OFFSET', 'DATE_AFTER_FIELD_OFFSET', 'DATE_NOT_SAME_DAY', 'DATE_APART_GT', 'DATE_APART_LT', 'DATE_APART_OUTSIDE_RANGE', 'TIME_OUTSIDE_RANGE'):
            reference = resolve_field(
                client, snapshot_id=snapshot_id, version_id=version_id,
                field_label=parsed.comparison_right_field,
                form_name=parsed.comparison_right_form or row.get('form_name', ''),
                group_name=parsed.comparison_right_group or '',
                visit_name=parsed.comparison_right_visit or row.get('visit', ''),
                project_id=project_id, visit_map=visit_map,
            )
            if operator == 'TIME_OUTSIDE_RANGE':
                result_exp = build_not_time_serial_expression(
                    target, reference,
                    unit=parsed.comparison_time_unit,
                    lower_bound=parsed.comparison_value,
                    upper_bound=parsed.comparison_upper_value,
                )
            elif operator in ('DATE_APART_GT', 'DATE_APART_LT'):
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
        elif operator in ('NUMBER_GT', 'NUMBER_LT', 'NUMBER_GTE', 'NUMBER_LTE'):
            comparison_symbol = {
                'NUMBER_GT': 'GT', 'NUMBER_LT': 'LT',
                'NUMBER_GTE': 'GTE', 'NUMBER_LTE': 'LTE',
            }[operator]
            result_exp = build_numeric_comparison_expression(target, comparison_symbol, parsed.comparison_value)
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
        elif operator in ('VALUE_COMBINATION_EQUAL', 'VALUE_COMBINATION_NOT_EQUAL'):
            # 解析器只允许前置字段为等于条件；最后一个目标字段可以是等于或
            # 不等于。路径由 DVP 显式给出时，每个字段按各自的访视/表单解析。
            clauses = parsed.condition_clauses or []
            if not clauses:
                raise ValueError('多字段取值组合缺少前置条件')
            condition_terms = []
            for clause in clauses:
                clause_mapping = map_field_reference(
                    project_id=project_id,
                    form_name=clause.get('form') or row.get('form_name', ''),
                    field_label=clause.get('field', ''),
                )
                condition = resolve_field(
                    client, snapshot_id=snapshot_id, version_id=version_id,
                    field_label=clause_mapping.field_label, form_name=clause_mapping.form_name,
                    group_name=clause.get('group') or '', visit_name=clause.get('visit') or row.get('visit', ''),
                    project_id=project_id, visit_map=visit_map,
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
                        result_exp=(
                            build_not_equal_expression(target, f"'{value}'")
                            if operator == 'VALUE_COMBINATION_NOT_EQUAL'
                            else build_equal_expression(target, f"'{value}'")
                        ),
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
            target_terms = [
                (
                    build_not_equal_expression(target, f"'{value}'")
                    if operator == 'VALUE_COMBINATION_NOT_EQUAL'
                    else build_equal_expression(target, f"'{value}'")
                )
                for value in mapped_target_values
            ]
            # “不为 A 或 B”的 DVP 语义是同时不等于 A、B；“为 A 或 B”则是
            # 任选其一。不能把两种多值关系统一为 OR。
            result_exp = (
                build_and_expression(target_terms)
                if operator == 'VALUE_COMBINATION_NOT_EQUAL'
                else build_or_expression(target_terms)
            )
            # 规则描述中“或”连接的前置取值条件必须保留 OR 语义；此前统一
            # 连接为 AND 会把“脊柱肿瘤有 或 脊柱结核有”错误收窄为两者同时有。
            if len(condition_terms) > 1 and all(
                clause.get('join_with_previous') == 'OR' for clause in clauses[1:]
            ):
                condition_exp = build_or_expression(condition_terms)
            else:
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

    # DVP 中的“体温/收缩压”等业务项目在该项目 CRF 内并非字段；目标已改写为
    # 同一重复行的“检查结果”，这里补回“检查项目=体温”这一不可缺失的行限定。
    # 这段只由 project_semantic_mapping 对已验证结构开启，拒绝通用名称猜测。
    if target_mapping.condition_field:
        semantic_field = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            field_label=target_mapping.condition_field,
            form_name=target_form,
            visit_name=target_visit,
            project_id=project_id,
            visit_map=visit_map,
            context_target=target,
            require_context_group=True,
            prefer_codelist=True,
            visit_scope=target_scope,
        )
        semantic_field = bind_to_target_instance(semantic_field, target)

        def _semantic_detail(value: str) -> dict:
            return build_logic_check_detail(
                target_obj=target,
                result_exp=result_exp,
                query_exp=query_exp,
                condition_exp=build_equal_expression(semantic_field, f"'{value}'"),
                iff=False,
            )

        try:
            semantic_value, mapping_note = resolve_codelist_value_with_grammar(
                client,
                field_selector=semantic_field,
                display_value=target_mapping.condition_value,
                make_detail_for_value=_semantic_detail,
            )
            if mapping_note:
                result.message = (result.message + '；' if result.message else '') + mapping_note
        except CodelistResolveError as cle:
            semantic_value = target_mapping.condition_value
            result.message = (result.message + '；' if result.message else '') + f'检查项目编码映射失败，回退原始值: {cle}'
        semantic_exp = build_equal_expression(semantic_field, f"'{semantic_value}'")
        condition_exp = build_and_expression([condition_exp or [], semantic_exp])
        result.message = (result.message + '；' if result.message else '') + target_mapping.reason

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


def _push_verified_rebind_rule(
    client: RdmpClient,
    parsed: ParsedCheck,
    draft: dict,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    dry_run: bool,
    result: PushResult,
    visit_map: Optional[dict],
) -> None:
    """重新绑定当前项目中已验证的完整规则 AST，再执行 grammarCheck。"""
    ast = parsed.verified_rule_ast or {}
    if not is_rebindable_logic_check(ast):
        raise ValueError('已验证规则 AST 不完整或包含未支持函数，无法安全重绑定')
    bindings = build_current_project_bindings(
        client, ast, project_id=project_id, version_id=version_id,
        snapshot_id=snapshot_id, visit_map=visit_map,
    )
    detail = compile_supported_rule(ast, bindings)
    # 文案已在匹配时做过规范化全等校验；仍以当前 DVP 文案作为最终查询文本。
    detail['queryExp'] = build_query_expression(draft.get('query_desc') or draft.get('rule_desc') or '')
    grammar_data = (client.grammar_check(detail).get('data') or {})
    result.grammar_valid = grammar_data.get('validOrNot')
    if not result.grammar_valid:
        result.status = 'failed'
        result.message = grammar_data.get('completeSentence') or '已验证表达式重绑定后的语法校验未通过'
        return
    if dry_run:
        result.status = 'dry_run_ok'
        result.message = f'已验证表达式重绑定通过（{len(bindings)} 个对象已重新解析；试运行未创建）'
        return
    oid = draft.get('rule_oid') or client.generate_rule_oid()
    client.create_rule(build_create_rule_payload(
        oid=oid,
        name=draft.get('rule_name', ''),
        desc=draft.get('rule_desc', ''),
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
        detail=detail,
    ))
    result.status = 'success'
    result.rule_oid = oid
    result.message = f'已验证表达式重绑定成功（{len(bindings)} 个对象已重新解析）'


def _hint_kwargs(hint: Optional[dict], *, fallback_scope: str = '', fallback_form_oid: str = '') -> dict:
    """仅传入结构 OID；UID/contextKey 必须由当前快照重新生成。

    ``fallback_form_oid`` 来自 form_resolver 已解析出的 DVP 表单 OID（复合表单会
    展开成具体子表单 OID）。首次推送没有已发布规则提示时，也必须用它收敛同名字段，
    否则“标本采集日期”这类 LAB 字段会在多个化验子表单间歧义。
    """
    if not hint:
        kwargs = {}
        if fallback_scope:
            kwargs['visit_scope'] = fallback_scope
        if fallback_form_oid:
            kwargs['form_oid'] = fallback_form_oid
        return kwargs
    hint_scope = scope_from_selector_path(hint.get('path') or '')
    if not hint_scope and str(hint.get('visit_oid') or '') == '*':
        # 条件 selector 常写成 $EG/$E/...，其 * 表示“相对于当前目标实例”。
        # 解析候选时沿用目标规则已验证的范围，随后再改写为相对路径。
        hint_scope = fallback_scope
    return {
        'field_oid': str(hint.get('field_oid') or ''),
        'form_oid': str(hint.get('form_oid') or fallback_form_oid or ''),
        'group_oid': str(hint.get('group_oid') or ''),
        # 通配范围属于 selector 结构的一部分；固定访视提示不能继承目标字段的
        # fallback_scope，避免把跨访视条件错误扩大为所有访视。
        'visit_scope': hint_scope,
    }


def _push_derived_calculation_rule(
    client: RdmpClient,
    parsed: ParsedCheck,
    draft: dict,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
    dry_run: bool,
    result: PushResult,
    visit_map: Optional[dict],
) -> None:
    """推送已由样本验证的 BMI 或显式四则运算衍生计算规则。"""
    row = parsed.dvp_row
    resolve_kwargs = {
        'snapshot_id': snapshot_id,
        'version_id': version_id,
        'form_name': row.get('form_name', ''),
        'visit_name': row.get('visit', ''),
        'project_id': project_id,
        'visit_map': visit_map,
    }
    target = resolve_field(client, field_label=parsed.target_field, **resolve_kwargs)
    if parsed.derived_function == 'BMI' and parsed.derived_input_fields == ['身高', '体重']:
        height = resolve_field(client, field_label='身高', **resolve_kwargs)
        weight = resolve_field(client, field_label='体重', **resolve_kwargs)
        condition_exp = build_bmi_expression(height, weight)
        calculation_label = 'BMI'
    elif parsed.derived_function == 'ARITHMETIC' and parsed.derived_expression:
        field_selectors = {
            label: resolve_field(client, field_label=label, **resolve_kwargs)
            for label in parsed.derived_input_fields
        }
        condition_exp = build_arithmetic_expression(parsed.derived_expression, field_selectors)
        calculation_label = '显式公式'
    else:
        raise ValueError('暂不支持该衍生计算函数或参数')
    detail = build_derived_calculate_detail(
        target_obj=target,
        condition_exp=condition_exp,
    )
    grammar_data = (client.grammar_check(detail).get('data') or {})
    result.grammar_valid = grammar_data.get('validOrNot')
    if not result.grammar_valid:
        result.status = 'failed'
        result.message = grammar_data.get('completeSentence') or f'{calculation_label}衍生计算语法校验未通过'
        return
    if dry_run:
        result.status = 'dry_run_ok'
        result.message = f'{calculation_label}衍生计算语法校验通过（试运行，未创建）'
        return
    oid = draft.get('rule_oid') or client.generate_rule_oid()
    client.create_rule(build_create_rule_payload(
        oid=oid,
        name=draft.get('rule_name', ''),
        desc=draft.get('rule_desc', ''),
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
        detail=detail,
    ))
    result.status = 'success'
    result.rule_oid = oid
    result.message = f'{calculation_label}衍生计算规则已创建到 RDMP'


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
        condition_mapping = map_field_reference(
            project_id=project_id,
            form_name=clause.get('form') or row.get('form_name', ''),
            field_label=clause.get('field', ''),
        )
        condition = resolve_field(
            client, snapshot_id=snapshot_id, version_id=version_id, field_label=condition_mapping.field_label,
            form_name=condition_mapping.form_name, visit_name=clause.get('visit') or row.get('visit', ''),
            group_name=clause.get('group', ''),
            project_id=project_id, visit_map=visit_map,
        )
        condition_selectors.append(condition)
        operator = clause.get('operator', 'EQUAL')
        if operator == 'NOT_NA':
            condition_terms.append(build_not_na_expression(condition))
            continue
        raw_value = condition_mapping.value_override or str(clause.get('value') or '')
        values = [value.strip() for value in raw_value.split('||') if value.strip()]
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
