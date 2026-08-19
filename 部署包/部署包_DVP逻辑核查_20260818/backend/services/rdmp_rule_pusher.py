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
)
from services.object_resolver import ObjectResolveError, build_visit_map, resolve_field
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
        cond = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            field_label=parsed.condition_field,
            form_name=row.get('form_name', ''),
            visit_name=row.get('visit', ''),
            project_id=project_id,
            visit_map=visit_map,
        )

        # CodeList 条件字段：将 DVP 中文条件值（如"是"）映射为 RDMP 可接受的编码值。
        # 通过 grammarCheck 试错：候选值首个通过语法校验的即为正确编码；
        # 非 CodeList 字段或非 CodeList 候选均不通过时，回退为原始值，避免破坏现有行为。
        raw_value = parsed.condition_value or ''
        mapped_value = raw_value
        if raw_value:
            def _make_detail_for_value(value: str) -> dict:
                return build_logic_check_detail(
                    target_obj=target,
                    result_exp=result_exp,
                    query_exp=query_exp,
                    condition_exp=build_equal_expression(cond, f"'{value}'"),
                    iff=False,
                )
            try:
                mapped_value, mapping_note = resolve_codelist_value_with_grammar(
                    client,
                    field_selector=cond,
                    display_value=raw_value,
                    make_detail_for_value=_make_detail_for_value,
                )
                if mapping_note:
                    result.message = (result.message + '；' if result.message else '') + mapping_note
            except CodelistResolveError as cle:
                result.message = (result.message + '；' if result.message else '') + f'CodeList 编码映射失败，回退原始值: {cle}'

        condition_exp = build_equal_expression(cond, f"'{mapped_value}'")
        iff = False

    elif parsed.check_type == 'LAB':
        # 实验室核查：使用 lbIsNormal / notLbIsNormal 临床判定函数
        # 1. 解析检查结果字段
        inspect_result = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            field_label=parsed.target_field,
            form_name=row.get('form_name', ''),
            visit_name=row.get('visit', ''),
            project_id=project_id,
            visit_map=visit_map,
        )
        # 2. 解析正常值范围字段
        normal_range = resolve_field(
            client,
            snapshot_id=snapshot_id,
            version_id=version_id,
            field_label='正常值范围',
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
                # 多个值：临床评估 != '值1' && 临床评估 != '值2'
                values = [v.strip() for v in cond_val.split('||') if v.strip()]
                if len(values) >= 2:
                    condition_exp = (
                        build_not_equal_expression(clinical_field, f"'{values[0]}'") +
                        [{'type': 'SYMBOL', 'subType': 'AND', 'code': '&&'}] +
                        build_not_equal_expression(clinical_field, f"'{values[1]}'")
                    )
                else:
                    condition_exp = build_not_equal_expression(clinical_field, f"'{values[0]}'")
            else:
                condition_exp = build_not_equal_expression(clinical_field, f"'{cond_val}'")
            iff = True
        else:
            condition_exp = None
            iff = None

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
