import json
import math
import re
from dataclasses import dataclass, field, asdict
from typing import Any

from openpyxl import load_workbook

# DVP 列名标准化映射
COLUMN_ALIASES = {
    '序号': 'seq',
    '核查id': 'check_id',
    '核查ID': 'check_id',
    '适用访视': 'visit',
    '所属模块': 'form_name',
    '数据库名称（表单名）': 'form_name',
    '数据库名称\n（表单名）': 'form_name',
    '核查变量标签': 'field_label',
    '核查变\n量标签': 'field_label',
    '变量标签': 'field_label',
    '核查内容': 'check_content',
    '核查描述': 'check_content',
    '质疑描述': 'query_desc',
    '疑问描述': 'query_desc',
    '核查方式': 'check_method',
    # 另一套常见的「逻辑核查」模板。相关数据点必须保存，供跨表单/跨访视
    # 规则的人工复核与后续扩展使用，不能在读 Excel 时丢掉。
    'id': 'check_id',
    '质疑产生访视/文件夹': 'visit',
    '质疑产生表单': 'form_name',
    '质疑产生数据点': 'field_label',
    '相关数据点': 'related_fields',
    '核查规则': 'check_content',
    '质疑文本': 'query_desc',
    # 「动态规则」页的列。它们的语义不能和普通逻辑核查混在一起，读取时会
    # 额外标记 source_kind，并由专用解析器处理。
    '动态规则类型': 'check_method',
    '起始访视/文件夹': 'visit',
    '起始表单': 'form_name',
    '起始数据点': 'field_label',
    '触发访视': 'activation_target_visit',
    '触发表单': 'activation_target_form',
    '触发数据点': 'activation_target_field',
    '动态规则': 'query_desc',
    # 「其他规则」页通常没有质疑文本，而以触发动作和规则描述表达语义。
    '触发动作': 'check_method',
    '规则描述': 'query_desc',
    '备注': 'related_fields',
    # 常见英文 DVP 模板（例如 sponsor/CRO 输出的 Edit Check 清单）
    'sn': 'seq',
    'no.': 'seq',
    'edit check id': 'check_id',
    'applicable visits': 'visit',
    'visit': 'visit',
    'domain': 'form_name',
    'form name': 'form_name',
    'form': 'form_name',
    'label': 'field_label',
    'variable label': 'field_label',
    'edit check description': 'check_content',
    'check description': 'check_content',
    'query description': 'query_desc',
    'query text': 'query_desc',
    'check type': 'check_method',
}


def _find_dvp_sheets_and_headers(workbook):
    """定位真正的 DVP 数据页和标题行。

    临床 DVP 通常包含封面、版本记录、签署页等；数据页也经常在标题上方保留
    一到两行说明。因此不能假定“第一个工作表的第一行就是表头”。只接受命中
    多个 DVP 标准列、且包含质疑描述列的行，避免把封面文字误识别为数据。
    """
    known = set(COLUMN_ALIASES.values())
    matched = []
    for ws in workbook.worksheets:
        # 部分 Excel 仅因格式残留就把 max_column 扩展到 XFD；DVP 表头本身不应
        # 扫描这些空列，否则会把一次解析放大到数百万单元格。
        header_max_col = min(ws.max_column, 256)
        for row_number, row in enumerate(
            ws.iter_rows(min_row=1, max_row=min(ws.max_row, 30), max_col=header_max_col, values_only=True),
            start=1,
        ):
            headers = [str(cell).strip() if cell is not None else '' for cell in row]
            mapped = set(_normalize_columns(headers).values())
            if 'query_desc' in mapped and len(mapped & known) >= 4:
                title = re.sub(r'\s+', '', ws.title or '').lower()
                if '其他规则' in title or 'otherrule' in title:
                    source_kind = 'OTHER_RULE'
                elif {'activation_target_visit', 'activation_target_form', 'activation_target_field'} <= mapped:
                    source_kind = 'DYNAMIC_RULE'
                else:
                    source_kind = 'LOGIC_CHECK'
                matched.append((ws, row_number, headers, source_kind))
                break
    return matched


def _find_dvp_sheet_and_header(workbook):
    """兼容旧调用：返回第一个可识别的规则工作表。"""
    matched = _find_dvp_sheets_and_headers(workbook)
    if matched:
        ws, row_number, headers, _ = matched[0]
        return ws, row_number, headers
    # 向后兼容原始单 sheet / 第一行表头模板；后续仍会按原规则返回空行或报错。
    ws = workbook[workbook.sheetnames[0]]
    headers = [str(cell).strip() if cell is not None else '' for cell in next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())]
    return ws, 1, headers


@dataclass
class DvpRow:
    seq: Any = None
    check_id: str = ''
    visit: str = ''
    form_name: str = ''
    field_label: str = ''
    check_content: str = ''
    query_desc: str = ''
    check_method: str = ''
    related_fields: str = ''
    source_kind: str = 'LOGIC_CHECK'
    activation_target_visit: str = ''
    activation_target_form: str = ''
    activation_target_field: str = ''
    row_index: int = 0
    parse_errors: list = field(default_factory=list)


@dataclass
class ParsedCheck:
    check_type: str
    check_type_label: str
    target_field: str
    # 比较规则的目标字段也可能写成显式跨访视路径。为空时沿用 DVP 当前行。
    target_visit: str = ''
    target_form: str = ''
    target_group: str = ''
    condition_field: str = ''
    condition_value: str = ''
    # 实验室函数的参考范围字段。必须使用 DVP/质疑描述中的实际字段名，不能写死。
    lab_normal_range_field: str = ''
    lab_use_not_lb: bool = False
    lab_condition_operator: str = 'NOT_EQUAL'
    # 条件必填的标准化子句；每个子句可携带显式访视/表单引用。
    condition_clauses: list[dict] = field(default_factory=list)
    comparison_operator: str = ''
    comparison_right_field: str = ''
    comparison_right_visit: str = ''
    comparison_right_form: str = ''
    comparison_right_group: str = ''
    # 组合比较的补充操作数。例如“[结束日期]+[结束时间]早于[开始日期]+[开始时间]”
    # 中，主目标是结束时间，两个 auxiliary 分别是结束日期、开始日期。
    comparison_left_auxiliary_field: str = ''
    comparison_left_auxiliary_visit: str = ''
    comparison_left_auxiliary_form: str = ''
    comparison_right_auxiliary_field: str = ''
    comparison_right_auxiliary_visit: str = ''
    comparison_right_auxiliary_form: str = ''
    activation_target_type: str = ''
    activation_targets: list[str] = field(default_factory=list)
    activation_target_visits: list[str] = field(default_factory=list)
    # 激活字段可显式指定其所在表单/字段组，避免同名字段在可重复结构中被误绑定。
    activation_target_forms: list[str] = field(default_factory=list)
    activation_target_groups: list[str] = field(default_factory=list)
    activation_excluded_forms: list[str] = field(default_factory=list)
    comparison_value: str = ''
    comparison_upper_value: str = ''
    # notTimeSerial 的时间单位，仅由 DVP 明确的“天/小时/分钟/秒”等写法产生。
    comparison_time_unit: str = ''
    # 衍生计算规则：函数名与输入字段均来自 DVP 中已识别的公式，禁止猜测。
    derived_function: str = ''
    derived_input_fields: list[str] = field(default_factory=list)
    # 算术衍生公式的安全中间表示，来自 DVP 的显式 ``[字段] = ...`` 写法。
    derived_expression: list[dict] = field(default_factory=list)
    # 与当前项目已发布规则完全一致时保留的 AST。推送时必须重新绑定当前快照的
    # selector，绝不复用来源 UID/contextKey。
    verified_rule_ast: dict = field(default_factory=dict)
    verified_source_rule_oid: str = ''
    dvp_row: dict = field(default_factory=dict)
    confidence: str = 'high'
    needs_manual: bool = False
    manual_reason: str = ''


def _normalize_columns(columns: list) -> dict:
    mapping = {}
    for col in columns:
        key = str(col).strip().replace('\n', '').lower()
        for alias, std in COLUMN_ALIASES.items():
            alias_key = alias.replace('\n', '').lower()
            if key == alias_key or str(col).strip() == alias:
                mapping[col] = std
                break
        else:
            mapping[col] = str(col).strip()
    return mapping


def _clean(val) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ''
    return str(val).strip()


def _normalize_seq(val, fallback: int) -> int:
    """Excel 序号为空或 NaN 时，回退为行号（从 1 起）。"""
    if val is None:
        return fallback
    if isinstance(val, float) and math.isnan(val):
        return fallback
    if isinstance(val, str):
        text = val.strip()
        if not text or text.lower() == 'nan':
            return fallback
        try:
            num = int(float(text))
            return num if num > 0 else fallback
        except ValueError:
            return fallback
    try:
        num = int(float(val))
        return num if num > 0 else fallback
    except (TypeError, ValueError):
        return fallback


def parse_dvp_excel(file_path: str, *, enrich_with_llm: bool = False) -> dict:
    rows = read_dvp_rows(file_path)
    return classify_dvp_rows(rows, enrich_with_llm=enrich_with_llm)


def read_dvp_rows(file_path: str) -> list[DvpRow]:
    """仅读取 Excel 并返回 DvpRow 列表，不进行 LLM 分类。"""
    wb = load_workbook(file_path, read_only=True, data_only=True)
    sheets = _find_dvp_sheets_and_headers(wb)
    if not sheets:
        ws, header_row, headers = _find_dvp_sheet_and_header(wb)
        sheets = [(ws, header_row, headers, 'LOGIC_CHECK')]
    if not sheets or not sheets[0][2]:
        wb.close()
        return []

    rows: list[DvpRow] = []
    for ws, header_row, headers, source_kind in sheets:
        col_map = _normalize_columns(headers)
        data_max_col = max((index + 1 for index, header in enumerate(headers) if header), default=0)
        for excel_row_index, record in enumerate(
            ws.iter_rows(min_row=header_row + 1, max_col=data_max_col, values_only=True),
            start=header_row + 1,
        ):
            # 英文/中文双语模板可能连续放两行表头。若该行本身再次命中多个标准列，
            # 它仍是表头而不是一条字段值恰好叫“疑问描述”的规则。
            record_cells = [str(cell).strip() if cell is not None else '' for cell in record]
            record_mapped = set(_normalize_columns(record_cells).values())
            if 'query_desc' in record_mapped and len(record_mapped & set(COLUMN_ALIASES.values())) >= 4:
                continue
            row_num = excel_row_index - header_row
            rec = {}
            for j, col_name in enumerate(headers):
                mapped = col_map.get(col_name, col_name)
                val = record[j] if j < len(record) else None
                rec[mapped] = val

            row = DvpRow(
                seq=_normalize_seq(rec.get('seq'), row_num),
                check_id=_clean(rec.get('check_id')),
                visit=_clean(rec.get('visit')),
                form_name=_clean(rec.get('form_name')),
                field_label=_clean(rec.get('field_label')),
                check_content=_clean(rec.get('check_content')),
                query_desc=_clean(rec.get('query_desc')),
                check_method=_clean(rec.get('check_method')),
                related_fields=_clean(rec.get('related_fields')),
                source_kind=source_kind,
                activation_target_visit=_clean(rec.get('activation_target_visit')),
                activation_target_form=_clean(rec.get('activation_target_form')),
                activation_target_field=_clean(rec.get('activation_target_field')),
                row_index=excel_row_index,
            )
            if not row.query_desc and not row.field_label:
                continue
            if not row.query_desc:
                # 一条缺少质疑描述的规则不应阻塞整份 DVP。保留原行并在分类阶段
                # 标为人工完善，便于用户定位 Excel 行号；绝不据字段标签猜测表达式。
                row.parse_errors.append('缺少质疑描述，无法自动生成逻辑规则')
            rows.append(row)
    wb.close()
    return rows


def classify_dvp_rows(rows: list[DvpRow], *, on_progress=None, enrich_with_llm: bool = False) -> dict:
    """按“本地规则优先、AI 补充”对 DvpRow 列表分类。

    本地规则模板先覆盖所有明确写法。默认不等待外部 AI，避免网络问题阻塞
    预览、构建和试运行；调用方可显式开启 ``enrich_with_llm`` 进行补充分类。
    """
    if not rows:
        return {'total_rows': 0, 'type_stats': {}, 'classification_source': 'none', 'classification_error': '空文件', 'rows': [], 'parsed_checks': []}

    parsed_checks = []
    for index, row in enumerate(rows, start=1):
        parsed_checks.append(_fallback_classify(row))
        if on_progress:
            on_progress(index, len(rows))
    classification_source = 'local'
    classification_error = '已使用本地确定性规则模板解析；复杂写法已标记为需人工完善。'
    if enrich_with_llm:
        enrich = enrich_local_checks_with_llm(rows, parsed_checks)
        classification_source = 'local+llm' if enrich['enriched_count'] else 'local'
        classification_error = enrich['message'] or classification_error

    type_stats = {}
    for p in parsed_checks:
        type_stats[p.check_type] = type_stats.get(p.check_type, 0) + 1

    return {
        'total_rows': len(rows),
        'type_stats': type_stats,
        'classification_source': classification_source,
        'classification_error': classification_error,
        'rows': [asdict(r) for r in rows],
        'parsed_checks': [asdict(p) for p in parsed_checks],
    }


def enrich_local_checks_with_llm(
    rows: list[DvpRow], parsed_checks: list[ParsedCheck], *, batch_size: int = 10, on_progress=None,
) -> dict:
    """仅让 AI 补充本地规则模板无法确定的 CUSTOM 条目。

    返回信息仅描述 AI 补充部分；任何 AI 异常都会保留原本地分类，绝不覆盖
    已验证的规则表达式。``on_progress`` 接收 (completed, total) 的 AI 候选进度。
    """
    candidate_indexes = [
        index for index, check in enumerate(parsed_checks)
        if (
            check.check_type == 'CUSTOM' and check.needs_manual
            and rows[index].source_kind != 'DYNAMIC_RULE' and bool(rows[index].query_desc)
        )
    ]
    if not candidate_indexes:
        return {'attempted_count': 0, 'enriched_count': 0, 'message': ''}

    errors = []
    enriched_count = 0
    completed = 0
    # 规则库只提供经脱敏的结构范式。检索失败时仍会返回内置范式，且绝不影响
    # 本地模板的解析结果。
    from services.rule_library_retriever import retrieve_rule_library_examples
    rule_library_examples = retrieve_rule_library_examples([rows[index] for index in candidate_indexes])
    for start in range(0, len(candidate_indexes), batch_size):
        indexes = candidate_indexes[start:start + batch_size]
        batch_rows = [rows[index] for index in indexes]
        try:
            ai_checks = classify_rows_with_llm_batched(
                batch_rows, batch_size=batch_size, rule_library_examples=rule_library_examples,
            )
        except Exception as exc:
            errors.append(str(exc))
            completed += len(indexes)
            if on_progress:
                on_progress(completed, len(candidate_indexes))
            # 配置或网络异常通常会在后续批次重复出现，不再放大等待时间。
            break

        for index, ai_check in zip(indexes, ai_checks):
            # AI 只可把原 CUSTOM 补充成可生成的明确类型；不能用不完整结果替换
            # 本地保守判断。
            if ai_check.check_type != 'CUSTOM' and not ai_check.needs_manual and ai_check.target_field:
                parsed_checks[index] = ai_check
                enriched_count += 1
        completed += len(indexes)
        if on_progress:
            on_progress(completed, len(candidate_indexes))

    if errors:
        message = (
            f'本地规则模板已完成解析；AI 补充 {enriched_count} 条。'
            f'其余复杂条目因 AI 不可用而保留人工完善：{errors[0]}'
        )
    elif enriched_count:
        message = f'本地规则模板优先解析，AI 补充识别 {enriched_count} 条复杂规则。'
    else:
        message = '本地规则模板已完成解析；AI 未补充出可安全生成的复杂规则，已标记为需人工完善。'
    return {
        'attempted_count': len(candidate_indexes),
        'enriched_count': enriched_count,
        'message': message,
    }


def _fallback_classify(row: DvpRow, reason: str = '') -> ParsedCheck:
    """根据已验证的 DVP 文本模板进行确定性分类。"""
    fallback_reason = reason or _manual_reason_for_unmatched_dvp(row)
    base = {
        'dvp_row': {
            'seq': row.seq,
            'check_id': row.check_id,
            'visit': row.visit,
            'form_name': row.form_name,
            'field_label': row.field_label,
            'related_fields': row.related_fields,
            'query_desc': row.query_desc,
            'check_method': row.check_method,
            'source_kind': row.source_kind,
            'activation_target_visit': row.activation_target_visit,
            'activation_target_form': row.activation_target_form,
            'activation_target_field': row.activation_target_field,
            'parse_errors': row.parse_errors,
            'row_index': row.row_index,
        }
    }
    if row.source_kind == 'DYNAMIC_RULE':
        return _extract_dynamic_rule_from_source(row, base)
    if row.source_kind == 'OTHER_RULE':
        return ParsedCheck(
            check_type='CUSTOM',
            check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'],
            target_field=row.field_label,
            needs_manual=True,
            manual_reason='其他规则已读取，当前尚无经真实 JSON 验证的自动构建模板，需人工完善',
            confidence='low',
            **base,
        )
    derived = _extract_derived_calculation(row)
    if derived:
        return ParsedCheck(
            check_type=derived['check_type'],
            check_type_label=CHECK_TYPE_LABELS_MAP[derived['check_type']],
            target_field=derived['target_field'],
            derived_function=derived['derived_function'],
            derived_input_fields=derived['derived_input_fields'],
            derived_expression=derived.get('derived_expression', []),
            needs_manual=False,
            confidence='high',
            **base,
        )
    if not row.query_desc:
        return ParsedCheck(
            check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
            needs_manual=True, manual_reason='DVP 缺少质疑描述，无法生成逻辑规则',
            confidence='low', **base,
        )

    site_required_rx = _regex_extract_site_code_required(row.query_desc)
    if site_required_rx:
        return ParsedCheck(
            check_type='CONDITIONAL_REQUIRED',
            check_type_label=CHECK_TYPE_LABELS_MAP['CONDITIONAL_REQUIRED'],
            needs_manual=False,
            confidence='high',
            **site_required_rx,
            **base,
        )

    activation_rx = _regex_extract_activation_from_desc(row.query_desc)
    if activation_rx:
        if activation_rx.get('check_type') == 'CUSTOM':
            return ParsedCheck(check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
                               needs_manual=True, manual_reason=activation_rx['manual_reason'], confidence='low', **base)
        return ParsedCheck(
            check_type=activation_rx['check_type'], check_type_label=CHECK_TYPE_LABELS_MAP[activation_rx['check_type']],
            target_field=activation_rx['target_field'], condition_field=activation_rx['condition_field'],
            condition_value=activation_rx['condition_value'], condition_clauses=activation_rx['condition_clauses'],
            activation_target_type=activation_rx['activation_target_type'], activation_targets=activation_rx['activation_targets'],
            activation_target_visits=activation_rx['activation_target_visits'],
            activation_target_forms=activation_rx['activation_target_forms'],
            activation_target_groups=activation_rx['activation_target_groups'],
            activation_excluded_forms=activation_rx.get('activation_excluded_forms', []),
            needs_manual=False, confidence='high', **base,
        )

    # 正则兜底：即便 LLM/Cursor 不可用，[字段]缺失 / [条件]为<值>，[字段]缺失 / 实验室判定 仍可确定性分类
    rx = _regex_extract_from_desc(row.query_desc)
    if _is_intable_activation(row) and rx and rx.get('check_type') == 'CONDITIONAL_REQUIRED':
        return ParsedCheck(
            check_type='INTABLE_ACTIVATION', check_type_label=CHECK_TYPE_LABELS_MAP['INTABLE_ACTIVATION'],
            target_field=rx['target_field'], condition_field=rx.get('condition_field', ''),
            condition_value=rx.get('condition_value', ''), condition_clauses=rx.get('condition_clauses', []),
            activation_target_type='FIELD', activation_targets=[rx['target_field']], needs_manual=False, confidence='high', **base,
        )
    if rx and rx.get('target_field'):
        ct = rx['check_type']
        cf = rx.get('condition_field', '')
        cv = rx.get('condition_value', '')
        if ct == 'CUSTOM':
            return ParsedCheck(
                check_type='CUSTOM',
                check_type_label='自定义逻辑核查',
                target_field=rx['target_field'],
                needs_manual=True,
                manual_reason=rx.get('manual_reason') or '条件写法无法安全解析',
                confidence='low',
                **base,
            )
        if ct == 'CONDITIONAL_REQUIRED' and (not cf or (not cv and not rx.get('condition_clauses'))):
            # 条件要素不全，保守退回人工，但保留已解析的目标字段
            return ParsedCheck(
                check_type='CUSTOM',
                check_type_label='自定义逻辑核查',
                target_field=rx['target_field'],
                condition_field=cf,
                condition_value=cv,
                needs_manual=True,
                manual_reason='正则已解析目标字段，但条件字段/条件值不全，需人工完善',
                confidence='low',
                **base,
            )
        return ParsedCheck(
            check_type=ct,
            check_type_label=CHECK_TYPE_LABELS_MAP[ct],
            target_field=rx['target_field'],
            condition_field=cf,
            condition_value=cv,
            condition_clauses=rx.get('condition_clauses', []),
            needs_manual=False,
            manual_reason='',
            confidence='medium',
            **base,
        )

    # 实验室核查兜底
    lab_rx = _regex_extract_lab_from_desc(row.query_desc)
    if lab_rx and lab_rx.get('target_field'):
        cv_full = lab_rx['condition_value']
        if lab_rx.get('second_clinical_value'):
            cv_full = f"{cv_full}||{lab_rx['second_clinical_value']}"
        return ParsedCheck(
            check_type='LAB',
            check_type_label=CHECK_TYPE_LABELS_MAP['LAB'],
            target_field=lab_rx['target_field'],
            condition_field=lab_rx['condition_field'],
            condition_value=cv_full,
            lab_normal_range_field=lab_rx.get('normal_range_field', ''),
            lab_use_not_lb=bool(lab_rx.get('use_not_lb')),
            lab_condition_operator=lab_rx.get('condition_operator', 'NOT_EQUAL'),
            needs_manual=False,
            manual_reason='',
            confidence='medium',
            **base,
        )

    comparison_rx = _regex_extract_comparison_from_desc(row.query_desc)
    if comparison_rx:
        comparison_rx = _apply_comparison_target_reference(comparison_rx)
        if comparison_rx.get('_unsafe_template'):
            return ParsedCheck(
                check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
                needs_manual=True, manual_reason=comparison_rx['_unsafe_template'], confidence='low', **base,
            )
        return ParsedCheck(
            check_type='COMPARISON',
            check_type_label=CHECK_TYPE_LABELS_MAP['COMPARISON'],
            needs_manual=False,
            confidence='medium',
            **comparison_rx,
            **base,
        )

    return ParsedCheck(
        check_type='CUSTOM',
        check_type_label='自定义逻辑核查',
        target_field='',
        needs_manual=True,
        manual_reason=fallback_reason,
        confidence='low',
        **base,
    )


def _manual_reason_for_unmatched_dvp(row: DvpRow) -> str:
    """为无法自动构建的 DVP 提供可操作的原因，不能把业务语义误当规则模板。

    这里仅细化人工队列的说明，不改变自动构建判定。尤其是“同一中心”或
    “前一次检查”这类描述，即使表单/字段名称能够匹配，也缺少 RDMP 单条规则
    所需的受试者范围、历史记录定位或去重键，不能据此生成猜测性表达式。
    """
    desc = re.sub(r'\s+', '', str(row.query_desc or ''))
    if any(token in desc for token in ('同一中心', '同中心', '中心相同')):
        return '该规则需要按中心汇总多个受试者的数据；当前 RDMP 单受试者规则不支持中心级汇总，需人工处理'
    if any(token in desc for token in ('前一次', '后一次', '上一次', '历史检查')):
        return '该规则需要定位同一受试者的历史检查/访视记录；DVP 未给出可唯一绑定的前次路径，需人工处理'
    if '重复' in desc and ('***' in desc or '记录' in desc):
        return '该规则需要在 Log 表的多条记录间去重；DVP 未给出记录匹配键或比较字段，需人工处理'
    if any(token in desc for token in ('首次报告', '总结报告', '对应的AE', '对应AE')):
        return '该规则需要关联 Log 表记录类型或跨表单记录；当前 DVP 未给出可唯一绑定的关联键，需人工处理'
    if any(token in desc for token in ('数据方导出', '医学人员确定', 'EDC相关内容', 'EDC 相关内容')):
        return '该规则依赖 EDC 外部清单、医学判定或外部来源数据对照，不能自动生成 RDMP 表达式'
    if '计算结果不一致' in desc and '总分' in desc:
        return '总分的连续评分区段不明确（存在小计或分段边界）；为避免错误加总，需人工确认'
    if '所有[纳入标准]' in desc and '所有[排除标准]' in desc:
        return '该规则涉及重复字段组的全量聚合与结论字段；请确认聚合结果应校验的目标字段后再构建'
    if '逻辑关系不一致' in desc:
        return 'DVP 仅描述“逻辑关系不一致”，未给出可执行的关系公式或比较运算，需人工完善'
    return '当前 DVP 写法未匹配已验证的本地表达式模板，需人工完善'


def _regex_extract_site_code_required(desc: str) -> dict | None:
    """解析“中心编码为 <01>，[字段]缺失”的受控条件必填写法。

    RDMP 的 getSiteCode 固定以 ``#var_code`` 为入参。仅接受中心编码与目标字段
    都显式写出的单条件模板，避免把“中心”一词误当成项目普通字段。
    """
    if not desc:
        return None
    match = re.search(
        r'(?:中心(?:编码|编号)?|site\s*code)\s*(?:填写)?(?:为|=|==)\s*'
        r'(?:<|＜)?\s*([A-Za-z0-9_-]+)\s*(?:>|＞)?\s*[，,、；;]\s*'
        r'\[([^\]]+)\]\s*(?:缺失|未填写|为空)',
        desc,
        re.IGNORECASE,
    )
    if not match:
        return None
    target = _parse_field_reference(match.group(2).strip())
    if not _is_safe_field_reference(match.group(2).strip(), target):
        return None
    site_code = match.group(1).strip()
    return {
        'target_field': target.get('field', ''),
        'target_visit': target.get('visit', ''),
        'target_form': target.get('form', ''),
        'target_group': target.get('group', ''),
        'condition_field': '中心编码',
        'condition_value': site_code,
        'condition_clauses': [{'operator': 'SITE_CODE_EQUAL', 'value': site_code}],
    }


def _split_dynamic_targets(value: str) -> list[str]:
    """拆分动态规则表格中的多访视/多字段单元格，不把访视名称中的“/”拆开。"""
    return [item.strip() for item in re.split(r'[\n\r、，,|｜]+', value or '') if item and item.strip() and item.strip() != 'NA']


def _extract_dynamic_rule_from_source(row: DvpRow, base: dict) -> ParsedCheck:
    """解析「动态规则」独立工作表中可无歧义构建的规则。

    该模板把源字段、目标访视/表单/字段拆成列，不能把其自然语言描述误交给
    普通比较规则解析器。缺少明确条件值、使用“问题页表单”等抽象目标时保守地
    留给人工处理。
    """
    desc = row.query_desc or ''
    # 来源 JSON 中，动态条件的 NOT_NA 由 FUNCTION/NOT_NA token 表示；DVP 常用
    # `字段=<>` 或“字段不为空”表达相同语义，不能误建成字段等于“<”。
    is_not_na = bool(re.search(r'(?:=\s*<\s*>|(?:填写为)?\s*不为空|非空)', desc))
    value_match = None if is_not_na else re.search(r'(?:填写为\s*|=\s*)<?([^>，。,；;\s]+)>?', desc)
    condition_value = value_match.group(1).strip() if value_match else ''
    condition_field = (row.field_label or '').strip()
    if not condition_field or (not condition_value and not is_not_na):
        return ParsedCheck(
            check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
            needs_manual=True,
            manual_reason='动态规则缺少可绑定的源字段或明确条件值（如提交事件/默认访视），需人工完善',
            confidence='low', **base,
        )

    target_fields = _split_dynamic_targets(row.activation_target_field)
    target_forms = _split_dynamic_targets(row.activation_target_form)
    target_visits = _split_dynamic_targets(row.activation_target_visit)
    clauses = [{
        'operator': 'NOT_NA' if is_not_na else 'EQUAL',
        'field': condition_field,
        'value': '' if is_not_na else condition_value,
    }]

    if target_fields:
        if not target_forms:
            return ParsedCheck(
                check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
                needs_manual=True, manual_reason='动态规则的目标字段缺少目标表单，无法安全绑定',
                confidence='low', **base,
            )
        target_form = target_forms[0]
        target_visit = target_visits[0] if target_visits else ''
        return ParsedCheck(
            check_type='INTABLE_ACTIVATION', check_type_label=CHECK_TYPE_LABELS_MAP['INTABLE_ACTIVATION'],
            target_field=target_fields[0], condition_field=condition_field, condition_value=condition_value,
            condition_clauses=clauses, activation_target_type='FIELD', activation_targets=target_fields,
            activation_target_visits=[target_visit] * len(target_fields),
            activation_target_forms=[target_form] * len(target_fields),
            activation_target_groups=[''] * len(target_fields), needs_manual=False, confidence='high', **base,
        )

    if not target_forms or any('问题页表单' in item for item in target_forms):
        return ParsedCheck(
            check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
            needs_manual=True, manual_reason='动态规则目标为问题页或未明确表单，无法安全绑定',
            confidence='low', **base,
        )

    excluded_match = re.fullmatch(r'除\s*\[([^\]]+)\]\s*外(?:其余)?所有表单', target_forms[0])
    if excluded_match:
        if not target_visits:
            return ParsedCheck(
                check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
                needs_manual=True, manual_reason='批量动态规则缺少明确目标访视，无法安全绑定',
                confidence='low', **base,
            )
        return ParsedCheck(
            check_type='DYNAMIC_ACTIVATION', check_type_label=CHECK_TYPE_LABELS_MAP['DYNAMIC_ACTIVATION'],
            target_field='', condition_field=condition_field, condition_value=condition_value,
            condition_clauses=clauses, activation_target_type='VISIT_FORMS', activation_targets=target_visits,
            activation_target_visits=target_visits, activation_target_forms=[''] * len(target_visits),
            activation_target_groups=[''] * len(target_visits),
            activation_excluded_forms=_split_dynamic_targets(excluded_match.group(1)),
            needs_manual=False, confidence='high', **base,
        )

    if len(target_forms) == 1 and target_visits:
        target_forms = target_forms * len(target_visits)
    elif not target_visits:
        target_visits = [row.visit] * len(target_forms)
    if len(target_forms) != len(target_visits):
        return ParsedCheck(
            check_type='CUSTOM', check_type_label=CHECK_TYPE_LABELS_MAP['CUSTOM'], target_field='',
            needs_manual=True, manual_reason='动态规则的目标访视与目标表单数量无法一一对应，需人工完善',
            confidence='low', **base,
        )
    return ParsedCheck(
        check_type='DYNAMIC_ACTIVATION', check_type_label=CHECK_TYPE_LABELS_MAP['DYNAMIC_ACTIVATION'],
        target_field=target_forms[0], condition_field=condition_field, condition_value=condition_value,
        condition_clauses=clauses, activation_target_type='FORM', activation_targets=target_forms,
        activation_target_visits=target_visits, activation_target_forms=target_forms,
        activation_target_groups=[''] * len(target_forms), needs_manual=False, confidence='high', **base,
    )


# ---------- LLM 分类（OpenAI 兼容接口，如火山引擎） ----------

CHECK_TYPE_LABELS_MAP = {
    'REQUIRED': '必填核查',
    'CONDITIONAL_REQUIRED': '条件必填核查',
    'COMPARISON': '比较/范围核查',
    'LAB': '实验室核查',
    'INTABLE_ACTIVATION': '表内激活',
    'DYNAMIC_ACTIVATION': '动态激活',
    'DERIVED_CALCULATE': '衍生计算',
    'VERIFIED_REBIND': '已验证规则重绑定',
    'CUSTOM': '自定义逻辑核查',
}


def _extract_derived_calculation(row: DvpRow) -> dict | None:
    """识别可安全构建的 BMI 或显式四则运算衍生公式。

    算术公式必须使用 ``[目标字段] = [字段A] + [字段B]`` 的完整方括号写法；
    只接受 ``+ - * /``、数字和括号，不从自然语言推测计算语义。
    """
    formula = (row.check_content or '').replace(' ', '')
    target = (row.field_label or '').strip()
    if not formula:
        return None

    # BMI 是 RDMP 已验证的专用函数，优先使用该函数而不是展开四则运算。
    if target.upper() == 'BMI' or '[BMI]' in formula.upper():
        is_bmi_formula = (
            re.search(r'\[BMI\].*=.*\[体重\].*[÷/].*\[身高\]', formula)
            and ('/100' in formula or '100*' in formula or '100）' in formula or '100)' in formula)
        )
        if is_bmi_formula:
            return {
                'check_type': 'DERIVED_CALCULATE',
                'target_field': 'BMI',
                'derived_function': 'BMI',
                'derived_input_fields': ['身高', '体重'],
            }

    normalized = (row.check_content or '').strip().translate(str.maketrans({
        '＝': '=', '＋': '+', '－': '-', '×': '*', '＊': '*', '／': '/', '÷': '/',
        '（': '(', '）': ')', '【': '[', '】': ']',
    }))
    match = re.match(r'^\s*\[([^\[\]]+)\]\s*=\s*(.+?)\s*[。；;]?\s*$', normalized)
    if not match:
        return None
    formula_target = match.group(1).strip()
    expression = _parse_explicit_arithmetic_expression(match.group(2).strip())
    # 当前 DVP 行与公式目标不一致时，无法确认写回字段，不能猜测。
    if not formula_target or (target and formula_target != target) or not expression:
        return None
    input_fields = list(dict.fromkeys(_expression_field_labels(expression)))
    # 自引用会形成循环计算；RDMP 即使允许表达式入库，也不应由 DVP 自动构建。
    if not input_fields or formula_target in input_fields:
        return None
    return {
        'check_type': 'DERIVED_CALCULATE',
        'target_field': formula_target,
        'derived_function': 'ARITHMETIC',
        'derived_input_fields': input_fields,
        'derived_expression': expression,
    }


def _parse_explicit_arithmetic_expression(expression: str) -> list[dict] | None:
    """将完全显式的 DVP 算术公式解析为受限 token 序列。"""
    tokens: list[dict] = []
    index = 0
    expect_operand = True
    while index < len(expression):
        char = expression[index]
        if char.isspace():
            index += 1
            continue
        if char == '[':
            end = expression.find(']', index + 1)
            if end < 0 or not expect_operand:
                return None
            label = expression[index + 1:end].strip()
            if not label:
                return None
            tokens.append({'kind': 'FIELD', 'value': label})
            index = end + 1
            expect_operand = False
            continue
        function = _parse_explicit_formula_function(expression, index)
        if function:
            if not expect_operand:
                return None
            token, index = function
            tokens.append(token)
            expect_operand = False
            continue
        if char.isdigit() or char == '.':
            if not expect_operand:
                return None
            number = re.match(r'(?:\d+(?:\.\d*)?|\.\d+)', expression[index:])
            if not number:
                return None
            tokens.append({'kind': 'NUMBER', 'value': number.group(0)})
            index += len(number.group(0))
            expect_operand = False
            continue
        if char == '(':
            if not expect_operand:
                return None
            tokens.append({'kind': 'LPAREN', 'value': char})
            index += 1
            continue
        if char == ')':
            if expect_operand:
                return None
            tokens.append({'kind': 'RPAREN', 'value': char})
            index += 1
            continue
        if char in '+-*/':
            if expect_operand:
                # 只允许数值常量的一元正负号，例如 [温度] * -1。
                if char in '+-' and index + 1 < len(expression) and (expression[index + 1].isdigit() or expression[index + 1] == '.'):
                    number = re.match(r'[+-](?:\d+(?:\.\d*)?|\.\d+)', expression[index:])
                    if number:
                        tokens.append({'kind': 'NUMBER', 'value': number.group(0)})
                        index += len(number.group(0))
                        expect_operand = False
                        continue
                return None
            tokens.append({'kind': 'OPERATOR', 'value': char})
            index += 1
            expect_operand = True
            continue
        return None
    if expect_operand or not _arithmetic_parentheses_balanced(tokens):
        return None
    return tokens


def _parse_explicit_formula_function(expression: str, index: int) -> tuple[dict, int] | None:
    """解析 DVP 明确写出的 floor([字段]) / getScore([字段], 计分类型)。"""
    floor_match = re.match(r'floor\s*\(\s*\[([^\]]+)\]\s*\)', expression[index:], re.IGNORECASE)
    if floor_match:
        label = floor_match.group(1).strip()
        if not label:
            return None
        return ({
            'kind': 'FUNCTION', 'name': 'FLOOR',
            'arguments': [{'kind': 'FIELD', 'value': label}],
        }, index + floor_match.end())
    score_match = re.match(
        r'getScore\s*\(\s*\[([^\]]+)\]\s*,\s*(\d+)\s*\)', expression[index:], re.IGNORECASE,
    )
    if score_match:
        label = score_match.group(1).strip()
        if not label:
            return None
        return ({
            'kind': 'FUNCTION', 'name': 'GET_SCORE',
            'arguments': [
                {'kind': 'FIELD', 'value': label},
                {'kind': 'NUMBER', 'value': score_match.group(2)},
            ],
        }, index + score_match.end())
    return None


def _expression_field_labels(tokens: list[dict]) -> list[str]:
    labels = []
    for token in tokens:
        if token.get('kind') == 'FIELD':
            labels.append(str(token.get('value') or ''))
        elif token.get('kind') == 'FUNCTION':
            labels.extend(_expression_field_labels(token.get('arguments') or []))
    return [label for label in labels if label]


def _arithmetic_parentheses_balanced(tokens: list[dict]) -> bool:
    depth = 0
    previous = ''
    for token in tokens:
        kind = token['kind']
        if kind == 'LPAREN':
            depth += 1
        elif kind == 'RPAREN':
            depth -= 1
            if depth < 0 or previous == 'LPAREN':
                return False
        previous = kind
    return depth == 0


def _build_classify_prompt(rows: list[DvpRow], rule_library_examples: list[dict] | None = None) -> str:
    payload = [
        {
            'seq': _normalize_seq(row.seq, i + 1),
            'visit': row.visit,
            'form_name': row.form_name,
            'field_label': row.field_label,
            'related_fields': row.related_fields,
            'query_desc': row.query_desc,
        }
        for i, row in enumerate(rows)
    ]
    library = rule_library_examples or []
    reference = ''
    if library:
        reference = (
            '\n\n以下是已验证规则库的结构参考，只用于学习规则类型与表达式形态。'
            '其中的字段、表单、访视和任何写法均不能照抄到当前规则：\n'
            f'{json.dumps(library, ensure_ascii=False, indent=2)}'
        )
    return f'请对以下 DVP 核查条目进行分类：\n{json.dumps(payload, ensure_ascii=False, indent=2)}{reference}'


_CLASSIFY_SYSTEM_PROMPT = """你是 EDC 临床试验 DVP（数据核查计划）分类专家。
请严格根据每条 DVP 核查条目的「质疑描述」及相关字段，判断应采用的 EDC 逻辑核查类型；不要使用「核查内容」作为分类依据。

核查类型（check_type）只能是以下之一：
- REQUIRED：必填核查，检查字段是否缺失（如 [字段]不能缺失）
- CONDITIONAL_REQUIRED：条件必填，满足条件时目标字段不能为空（如 [A]为<是>，[B]不能缺失）
- COMPARISON：比较/范围核查，涉及大于、小于、区间、日期比较等
- LAB：实验室核查，涉及实验室检查结果与正常值范围的临床判定（如 [检查结果]在[正常值范围]内，[临床意义]填为<正常>）。使用 lbIsNormal/notLbIsNormal 等临床判定函数
- CUSTOM：自定义逻辑核查，复杂跨表单/跨字段逻辑，无法简单模板化

请严格只输出 JSON 数组，不要 markdown 代码块，不要额外说明。每个元素格式：
{
  "seq": "<序号，与输入一致>",
  "check_type": "REQUIRED|CONDITIONAL_REQUIRED|COMPARISON|LAB|CUSTOM",
  "check_type_label": "中文类型名",
  "target_field": "从质疑描述中抽取的目标字段中文名；抽取不到则为空字符串，不得使用核查变量标签兜底",
  "condition_field": "从质疑描述中抽取的条件字段；无或抽取不到则空字符串",
  "condition_value": "从质疑描述中抽取的条件值；无或抽取不到则空字符串",
  "needs_manual": true或false,
  "manual_reason": "需人工时说明原因，否则空字符串；当表达式字段无法从质疑描述抽取时必须说明",
  "confidence": "high|medium|low",
  "reasoning": "一句话分类依据"
}

严格要求：
- target_field、condition_field、condition_value 只能来自「质疑描述」。
- 不允许用「核查变量标签」或「核查内容」补全表达式字段。
- 规则库样例仅用于判断规则结构；不得复用其中的字段名、表单名、访视、对象路径、取值或函数参数。
- 无法从当前条目明确抽取的内容必须保留为空并标记 needs_manual=true，绝不能猜测。
- REQUIRED 必须能从质疑描述抽取 target_field，否则 needs_manual=true。
- CONDITIONAL_REQUIRED 必须能从质疑描述抽取 target_field、condition_field、condition_value，否则 needs_manual=true。
- LAB 类型特征：[检查结果]在/不在[正常值范围]内，涉及正常值范围判定。target_field 为「检查结果」，condition_field 为「临床评估」，condition_value 为质疑描述中临床评估的期望取值。
- LAB 必须能从质疑描述抽取 target_field、condition_field、condition_value，否则 needs_manual=true。
- 抽取不到的字段返回空字符串，不要猜测。
"""


def _extract_json_array(text: str) -> list:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and 'results' in data:
            return data['results']
    except json.JSONDecodeError:
        pass
    match = re.search(r'\[[\s\S]*\]', text)
    if match:
        return json.loads(match.group())
    raise ValueError('无法解析 LLM 返回的 JSON')


def _regex_extract_from_desc(desc: str) -> dict | None:
    """从质疑描述用正则确定性抽取核查要素（兜底用，仅依赖质疑描述本身，不引用核查变量标签）。

    支持三种典型写法：
      - 必填：     [字段]缺失，请核对。
      - 条件必填： [条件]为<值>，[字段]缺失，请核对。  /  [条件]填写为值，[字段]缺失
      - 实验室：   [检查结果]填写在[正常值范围]内，[临床意义]填写不为<正常>
    返回 dict（check_type / target_field / condition_field / condition_value）或 None。
    """
    if not desc:
        return None
    # 条件必填：多个条件用“且/并且”连接；跨表单或跨访视必须显式写明路径，
    # 例如 [访视=V1；表单=筛选；字段=是否入组]填写为<是>，[随机号]缺失。
    m = re.search(r'^(.*?)\s*[，,]\s*\[([^\]]+)\]\s*缺失', desc.strip())
    if m and m.group(1).lstrip().startswith('['):
        # 仅在连接词后紧跟下一字段引用时切分，避免把选项值里的“且”拆开。
        pieces = [part.strip() for part in re.split(r'\s*(?:且|并且)\s*(?=\[)', m.group(1)) if part.strip()]
        clauses = [_parse_required_condition_clause(part) for part in pieces]
        if clauses and all(clauses):
            first = clauses[0]
            return {
                'check_type': 'CONDITIONAL_REQUIRED',
                'target_field': m.group(2).strip(),
                'condition_field': first['field'],
                'condition_value': first.get('value', ''),
                'condition_clauses': clauses,
            }
        # 识别出“条件 + 缺失”外形但无法完整解析时，必须交人工，不能退化成
        # 无条件必填而改变规则语义。
        return {
            'check_type': 'CUSTOM',
            'target_field': m.group(2).strip(),
            'manual_reason': '条件必填写法无法安全解析，请按标准条件模板填写或人工完善',
        }
    # 必填
    m = re.search(r'\[([^\]]+)\]\s*缺失', desc)
    if m:
        target = m.group(1).strip()
        if target:
            return {
                'check_type': 'REQUIRED',
                'target_field': target,
                'condition_field': '',
                'condition_value': '',
            }
    return None


def _regex_extract_activation_from_desc(desc: str) -> dict | None:
    """解析 DVP 的激活标准写法，不猜测目标层级。

    - 表内激活：`[条件]填写为<值>，激活字段[目标字段]`
      可用 `[访视=…；表单=…；字段组=…；字段=…]` 锁定可重复结构中的目标。
    - 动态激活：`[条件]填写为<值>，激活表单【目标表单】`
    - 动态字段组激活：`[条件]填写为<值>，激活字段组【表单=…；字段组=…】`
    - 批量动态激活：`[条件]填写为<值>，激活访视【V2|V3】全部表单`
    - 访视范围激活：`[条件]填写为<值>，激活访视范围【V4|V10】全部表单`
    """
    if not desc:
        return None
    m = re.search(
        r'^\s*(.*?)\s*[，,]\s*激活访视范围\s*[【\[]([^】\]]+)[】\]]\s*(?:全部|所有)表单',
        desc,
    )
    target_type = 'VISIT_RANGE_FORMS'
    if m:
        clauses = [_parse_required_condition_clause(part.strip()) for part in re.split(r'\s*(?:且|并且)\s*(?=\[)', m.group(1)) if part.strip()]
        endpoints = [value.strip() for value in m.group(2).split('|') if value.strip()]
        if not clauses or not all(clauses) or len(endpoints) != 2:
            return {'check_type': 'CUSTOM', 'manual_reason': '访视范围激活需使用两个明确的起止访视名称'}
        return {
            'check_type': 'DYNAMIC_ACTIVATION',
            'target_field': '',
            'activation_targets': endpoints,
            'activation_target_visits': endpoints,
            'activation_target_forms': ['', ''],
            'activation_target_groups': ['', ''],
            'activation_excluded_forms': [],
            'condition_field': clauses[0]['field'],
            'condition_value': clauses[0].get('value', ''),
            'condition_clauses': clauses,
            'activation_target_type': target_type,
        }

    m = re.search(
        r'^\s*(.*?)\s*[，,]\s*激活访视\s*[【\[]([^】\]]+)[】\]]\s*(?:全部|所有)表单'
        r'(?:\s*[（(]\s*排除\s*[【\[]([^】\]]+)[】\]]\s*[）)])?', desc,
    )
    target_type = 'VISIT_FORMS'
    if m:
        clauses = [_parse_required_condition_clause(part.strip()) for part in re.split(r'\s*(?:且|并且)\s*(?=\[)', m.group(1)) if part.strip()]
        target_visits = [value.strip() for value in m.group(2).split('|') if value.strip()]
        excluded_forms = [value.strip() for value in (m.group(3) or '').split('|') if value.strip()]
        if not clauses or not all(clauses) or not target_visits:
            return {'check_type': 'CUSTOM', 'manual_reason': '批量激活规则条件或访视无法安全解析，请使用明确字段条件和访视名称'}
        return {
            'check_type': 'DYNAMIC_ACTIVATION',
            'target_field': '',
            'activation_targets': target_visits,
            'activation_target_visits': target_visits,
            'activation_target_forms': [''] * len(target_visits),
            'activation_target_groups': [''] * len(target_visits),
            'activation_excluded_forms': excluded_forms,
            'condition_field': clauses[0]['field'],
            'condition_value': clauses[0].get('value', ''),
            'condition_clauses': clauses,
            'activation_target_type': target_type,
        }

    m = re.search(r'^\s*(.*?)\s*[，,]\s*激活字段组\s*[【\[]([^】\]]+)[】\]]', desc)
    target_type = 'ITEM_GROUP'
    if not m:
        m = re.search(r'^\s*(.*?)\s*[，,]\s*(?:激活表单\s*|---\s*激活\s*)[【\[]([^】\]]+)[】\]](?:LOG表)?', desc)
        target_type = 'FORM'
    if not m:
        m = re.search(r'^\s*(.*?)\s*[，,]\s*激活字段\s*\[([^\]]+)\]', desc)
        target_type = 'FIELD'
    if not m:
        return None
    # 与条件必填一致：仅在连接词后紧跟字段引用时切分，避免选项文本中的“且”
    # 被错误解释为逻辑 AND。
    clauses = [_parse_required_condition_clause(part.strip()) for part in re.split(r'\s*(?:且|并且)\s*(?=\[)', m.group(1)) if part.strip()]
    raw_targets = [value.strip() for value in m.group(2).split('|') if value.strip()]
    targets, target_visits, target_forms, target_groups = [], [], [], []
    for raw_target in raw_targets:
        parsed_target = _parse_activation_target(raw_target, target_type)
        if not parsed_target:
            return {'check_type': 'CUSTOM', 'manual_reason': '激活目标路径不完整，请使用明确的表单或字段名称'}
        targets.append(parsed_target['target'])
        target_visits.append(parsed_target.get('visit', ''))
        target_forms.append(parsed_target.get('form', ''))
        target_groups.append(parsed_target.get('group', ''))
    if not clauses or not all(clauses) or not targets:
        return {'check_type': 'CUSTOM', 'manual_reason': '激活规则条件无法安全解析，请使用明确字段条件'}
    if any(clause.get('operator') == 'IS_NA' for clause in clauses):
        return {'check_type': 'CUSTOM', 'manual_reason': '激活规则不支持以字段缺失作为条件，需人工完善'}
    return {
        'check_type': 'DYNAMIC_ACTIVATION' if target_type in ('FORM', 'ITEM_GROUP', 'VISIT_FORMS', 'VISIT_RANGE_FORMS') else 'INTABLE_ACTIVATION',
        'target_field': targets[0],
        'activation_targets': targets,
        'activation_target_visits': target_visits,
        'activation_target_forms': target_forms,
        'activation_target_groups': target_groups,
        'activation_excluded_forms': [],
        'condition_field': clauses[0]['field'],
        'condition_value': clauses[0].get('value', ''),
        'condition_clauses': clauses,
        'activation_target_type': target_type,
    }


def _is_intable_activation(row: DvpRow) -> bool:
    return any(word in (row.check_method or '') for word in ('表内激活', '字段激活', 'INTABLE_ACTIVATION'))


def _parse_activation_target(raw_target: str, target_type: str) -> dict | None:
    """解析激活目标；字段目标可锁定到表单/字段组路径。"""
    if not any(marker in raw_target for marker in ('访视=', '表单=', '字段组=', '字段=')):
        return {'target': raw_target}
    parts = {}
    for part in re.split(r'[；;]', raw_target):
        if '=' in part:
            key, value = part.split('=', 1)
            parts[key.strip()] = value.strip()
    key = {'FORM': '表单', 'ITEM_GROUP': '字段组', 'FIELD': '字段'}[target_type]
    if not parts.get(key):
        return None
    return {
        'target': parts[key],
        'visit': parts.get('访视', ''),
        'form': parts.get('表单', ''),
        'group': parts.get('字段组', ''),
    }


def _parse_required_condition_clause(text: str) -> dict | None:
    """解析条件必填的一个明确子句，不推断省略的字段路径。

    有些实验室 DVP 在条件字段前重复写了一次当前表单名，例如
    ``[血常规] [临床意义]填写为<正常>，[检查结果]缺失``。前一个方括号
    只是表单上下文，并非可参与表达式的字段；仅当第二个方括号紧接明确操作符
    时忽略它，避免把普通的两个字段引用擅自折叠。
    """
    text = text.strip()
    m = re.fullmatch(
        r'(?:\[[^\]]+\]\s+)?\[([^\]]+)\]\s*'
        r'(填写为|为|不为空|未填写|缺失|包含|不包含|未包含)\s*(.*)',
        text,
    )
    if not m:
        return None
    raw_ref = m.group(1).strip()
    ref = _parse_field_reference(raw_ref)
    if any(marker in raw_ref for marker in ('访视=', '表单=', '字段组=', '字段=')) and not (ref.get('visit') and ref.get('form')):
        return None
    operator_text = m.group(2)
    tail = m.group(3).strip()
    operator = {
        '填写为': 'EQUAL', '为': 'EQUAL', '不为空': 'NOT_NA',
        '未填写': 'IS_NA', '缺失': 'IS_NA',
        '包含': 'INCLUDE', '不包含': 'NOT_INCLUDE', '未包含': 'NOT_INCLUDE',
    }[operator_text]
    if operator not in ('NOT_NA', 'IS_NA') and not tail:
        return None
    values = [value.strip() for value in re.findall(r'<([^>＞]+)>', tail) if value.strip()]
    # “不包含 A 或 B”在自然语言中存在“任一不包含”与“两个均不包含”两种
    # 语义，不能靠 OR/AND 猜测；要求拆成两条规则或人工处理。
    if operator == 'NOT_INCLUDE' and len(values) > 1:
        return None
    value = '||'.join(values) if len(values) > 1 else (values[0] if values else tail.strip('<>（）() '))
    if operator not in ('NOT_NA', 'IS_NA') and not value:
        return None
    return {'operator': operator, 'value': value, **ref}


def _regex_extract_lab_from_desc(desc: str) -> dict | None:
    """从质疑描述用正则抽取实验室核查要素（兜底用）。

    典型写法：
      [检查结果]填写在[正常值范围]内，[临床意义]填写不为<正常>，……
      [检查结果]填写不在[正常值范围]内，[临床意义]填写不为<异常无临床意义>或<异常有临床意义>，……

    返回 dict（check_type=LAB / target_field / condition_field / condition_value / normal_range_field / use_not_lb）或 None。
    """
    if not desc:
        return None
    # 完整规则 JSON 已验证结果表达式使用 lbIsNormal/notLbIsNormal。这里仅
    # 接受 DVP 明确写出的范围方向和临床意义取值，不能仅凭“异常”字样猜方向。
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写(?:为)?\s*(?:(?:<[^>＞]*>|＜[^＞]*＞)\s*)?[，,]?\s*)?'
        r'(不在|在)\s*(?:\[([^\]]+)\]|(正常(?:值)?范围))\s*(?:内|外)?\s*[，,]\s*'
        r'\[([^\]]+)\]\s*(?:填写)?\s*(填写不为|不应填写为|未填写为|不为|填写为|为)\s*'
        r'(?:<|＜|&lt;)\s*([^>＞]+)\s*(?:>|＞|&gt;)',
        desc
    )
    if not m:
        return None
    inspect_result = m.group(1).strip()      # 检查结果
    in_or_out = m.group(2).strip()            # "在" 或 "不在"
    normal_range = (m.group(3) or m.group(4)).strip()
    clinical_field = m.group(5).strip()       # 临床意义
    condition_text = m.group(6).strip()
    clinical_value = m.group(7).strip()       # 期望值（如 "正常"）

    # 检查是否有 "或<值2>" 的第二个值
    second_value = ''
    m2 = re.match(r'\s*或\s*(?:<|＜|&lt;)\s*([^>＞]+)\s*(?:>|＞|&gt;)', desc[m.end():])
    if m2:
        second_value = m2.group(1).strip()

    use_not_lb = '不在' in in_or_out

    return {
        'check_type': 'LAB',
        'target_field': inspect_result,
        'condition_field': clinical_field,
        'condition_value': clinical_value,
        'normal_range_field': normal_range,
        'use_not_lb': use_not_lb,
        'condition_operator': (
            'NOT_EQUAL' if condition_text in ('填写不为', '不应填写为', '未填写为', '不为') else 'EQUAL'
        ),
        'second_clinical_value': second_value,
    }


def _regex_extract_comparison_from_desc(desc: str) -> dict | None:
    """解析可安全模板化的日期/时间与数值比较写法。

    仅处理明确的两个字段比较或确定数值阈值；访视窗、单位换算、跨访视路径等
    缺少结构信息的写法不在这里猜测。
    """
    if not desc:
        return None
    # DVP 中跨表单字段常写作连续的“[访视][表单][字段]”或“[表单][字段]”。
    # 将其转换成显式路径格式，后续所有比较模板都能复用同一套路径校验与字段
    # 解析。二段式仅表示“当前访视下的表单+字段”，不会猜测跨访视位置。
    desc = _normalize_bracketed_field_paths(desc)
    # 日期 + 时间组合先后。这里要求两个端点都完整写出，避免将仅日期或仅时间
    # 的比较误编译为 timestamp 比较；每个字段也可使用显式跨访视引用。
    m = re.search(
        r'\[([^\]]+)\]\s*\+\s*\[([^\]]+)\]\s*(早于|晚于)\s*\[([^\]]+)\]\s*\+\s*\[([^\]]+)\]',
        desc,
    )
    if m:
        raw_parts = [m.group(index).strip() for index in (1, 2, 4, 5)]
        left_date, left_time, right_date, right_time = [_parse_field_reference(part) for part in raw_parts]
        if not all(_is_safe_field_reference(raw, part) for raw, part in zip(raw_parts, (left_date, left_time, right_date, right_time))):
            # 已识别为组合日期时间，但路径残缺；阻止后续通用“早于/晚于”
            # 正则把其中的时间/日期片段误编译为单字段日期比较。
            return {'_unsafe_template': '日期+时间组合比较的显式路径不完整'}
        return {
                'target_field': left_time['field'],
                'comparison_operator': 'DATETIME_BEFORE' if m.group(3) == '早于' else 'DATETIME_AFTER',
                'comparison_right_field': right_time['field'],
                'comparison_right_visit': right_time.get('visit', ''),
                'comparison_right_form': right_time.get('form', ''),
                'comparison_left_auxiliary_field': left_date['field'],
                'comparison_left_auxiliary_visit': left_date.get('visit', ''),
                'comparison_left_auxiliary_form': left_date.get('form', ''),
                'comparison_right_auxiliary_field': right_date['field'],
                'comparison_right_auxiliary_visit': right_date.get('visit', ''),
                'comparison_right_auxiliary_form': right_date.get('form', ''),
        }
    # 同日时间先后必须带“同日/当天”限定。仅“早于”默认仍按既有日期比较
    # 处理，不能根据字段名猜测控件类型。
    m = re.search(r'\[([^\]]+)\]\s*(同日|当天)\s*(早于|晚于)\s*\[([^\]]+)\]', desc)
    if m:
        raw_target, raw_right = m.group(1).strip(), m.group(4).strip()
        target, right_ref = _parse_field_reference(raw_target), _parse_field_reference(raw_right)
        if not (_is_safe_field_reference(raw_target, target) and _is_safe_field_reference(raw_right, right_ref)):
            return {'_unsafe_template': '同日时间比较的显式路径不完整'}
        right = _parse_comparison_reference(raw_right)
        return {
            'target_field': target['field'],
            'comparison_operator': 'TIME_WITHIN_DAY_BEFORE' if m.group(3) == '早于' else 'TIME_WITHIN_DAY_AFTER',
            **right,
        }
    # 数值差值校验：只接受明确的“目标 不等于 A - B”，避免把普通连字符或
    # 文字中的减法关系误解为可自动建库的算术表达式。
    m = re.search(r'\[([^\]]+)\]\s*不等于\s*\[([^\]]+)\]\s*[-－]\s*\[([^\]]+)\]', desc)
    if m:
        raw_parts = [m.group(index).strip() for index in (1, 2, 3)]
        target, minuend, subtrahend = [_parse_field_reference(part) for part in raw_parts]
        if not all(_is_safe_field_reference(raw, part) for raw, part in zip(raw_parts, (target, minuend, subtrahend))):
            return {'_unsafe_template': '数值差值比较的显式路径不完整'}
        return {
                'target_field': target['field'],
                'comparison_operator': 'NUMBER_DIFFERENCE_NOT_EQUAL',
                'comparison_right_field': minuend['field'],
                'comparison_right_visit': minuend.get('visit', ''),
                'comparison_right_form': minuend.get('form', ''),
                'comparison_right_auxiliary_field': subtrahend['field'],
                'comparison_right_auxiliary_visit': subtrahend.get('visit', ''),
                'comparison_right_auxiliary_form': subtrahend.get('form', ''),
        }
    # 两字段比较。优先匹配两个明确字段引用；数值差值表达式已在上方优先处理，
    # 避免把 ``A != B - C`` 错识别为普通字段比较。
    # 两字段数值比较常直接使用 >= / ≤ 等符号（如“[舒张压]≥[收缩压]”）。
    # 字段两侧都是显式引用时，可安全映射为与中文“大于/小于”相同的表达式。
    m = re.search(r'\[([^\]]+)\]\s*(?:填写)?\s*(不等于|等于|大于|小于|!=|≠|=|>=|<=|≥|≤|>|<|＞|＜)\s*\[([^\]]+)\]', desc)
    if m:
        raw_target, raw_right = m.group(1).strip(), m.group(3).strip()
        target, right_ref = _parse_field_reference(raw_target), _parse_field_reference(raw_right)
        if not (_is_safe_field_reference(raw_target, target) and _is_safe_field_reference(raw_right, right_ref)):
            return {'_unsafe_template': '字段相等/不等比较的显式路径不完整'}
        return {
            'target_field': target['field'],
            'comparison_operator': {
                '不等于': 'FIELD_NOT_EQUAL', '!=': 'FIELD_NOT_EQUAL', '≠': 'FIELD_NOT_EQUAL',
                '等于': 'FIELD_EQUAL', '=': 'FIELD_EQUAL',
                '大于': 'FIELD_GREATER_THAN', '>': 'FIELD_GREATER_THAN', '＞': 'FIELD_GREATER_THAN',
                '>=': 'FIELD_GREATER_THAN_OR_EQUAL', '≥': 'FIELD_GREATER_THAN_OR_EQUAL',
                '小于': 'FIELD_LESS_THAN', '<': 'FIELD_LESS_THAN', '＜': 'FIELD_LESS_THAN',
                '<=': 'FIELD_LESS_THAN_OR_EQUAL', '≤': 'FIELD_LESS_THAN_OR_EQUAL',
            }[m.group(2)],
            **_parse_comparison_reference(raw_right),
        }
    # 一部分历史 DVP 仅漏掉右侧字段的方括号，例如
    # ``[舒张压]大于收缩压，请核对``。右侧仍是完整、无歧义的字段标签，
    # 而非从其他列或业务常识推断，因此可按同一表单的字段比较处理。只接受
    # 单个字段标签、紧随句末分隔符的窄写法；数字阈值、带空格的自然语言和
    # “实际情况”等描述性对象仍由后续模板或人工处理。
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写)?\s*'
        r'(不等于|等于|大于|小于|!=|≠|=|>=|<=|≥|≤|>|<|＞|＜)\s*'
        r'([^\[\]，,。；;\s][^，,。；;\s]*)\s*(?:[，,。；;]|$)',
        desc,
    )
    if m:
        raw_target, raw_right = m.group(1).strip(), m.group(3).strip()
        if (
            re.fullmatch(r'[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9_（）()\-]*', raw_right)
            and raw_right not in {'实际情况', '计算结果'}
        ):
            target, right_ref = _parse_field_reference(raw_target), _parse_field_reference(raw_right)
            if not (_is_safe_field_reference(raw_target, target) and _is_safe_field_reference(raw_right, right_ref)):
                return {'_unsafe_template': '字段相等/不等比较的显式路径不完整'}
            return {
                'target_field': target['field'],
                'comparison_operator': {
                    '不等于': 'FIELD_NOT_EQUAL', '!=': 'FIELD_NOT_EQUAL', '≠': 'FIELD_NOT_EQUAL',
                    '等于': 'FIELD_EQUAL', '=': 'FIELD_EQUAL',
                    '大于': 'FIELD_GREATER_THAN', '>': 'FIELD_GREATER_THAN', '＞': 'FIELD_GREATER_THAN',
                    '>=': 'FIELD_GREATER_THAN_OR_EQUAL', '≥': 'FIELD_GREATER_THAN_OR_EQUAL',
                    '小于': 'FIELD_LESS_THAN', '<': 'FIELD_LESS_THAN', '＜': 'FIELD_LESS_THAN',
                    '<=': 'FIELD_LESS_THAN_OR_EQUAL', '≤': 'FIELD_LESS_THAN_OR_EQUAL',
                }[m.group(2)],
                **_parse_comparison_reference(raw_right),
            }
    # 多字段枚举组合。前置字段必须为“等于”；最后一个目标字段允许“等于”或
    # “不等于”。这样可覆盖“组别=试验组，手术方式不为指定值”，又不把
    # “A 不为 X，B 为 Y”这类条件方向不明确的句子擅自编译。
    combo_matches = list(re.finditer(
        r'\[([^\]]+)\]\s*(填写不为|未填写为|填写为|写为|不为|填写)\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)'
        r'(?P<choices>(?:\s*或\s*(?:<|＜)\s*[^>＞]+\s*(?:>|＞))*)',
        desc,
    ))
    if len(combo_matches) >= 2 and not desc[:combo_matches[0].start()].strip():
        connectors_safe = True
        clauses = []
        for index, match in enumerate(combo_matches):
            join_with_previous = 'AND'
            if index:
                connector = desc[combo_matches[index - 1].end():match.start()]
                if not re.fullmatch(r'\s*[，,、且并且或]+\s*', connector):
                    connectors_safe = False
                    break
                if '或' in connector:
                    join_with_previous = 'OR'
            values = [match.group(3).strip()]
            values.extend(re.findall(r'或\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)', match.group('choices')))
            if not all(values) or any(value.upper() in {'XXXX', 'XXX'} for value in values):
                connectors_safe = False
                break
            raw_field = match.group(1).strip()
            reference = _parse_field_reference(raw_field)
            if not _is_safe_field_reference(raw_field, reference):
                connectors_safe = False
                break
            value_operator = 'NOT_EQUAL' if match.group(2) in ('填写不为', '未填写为', '不为') else 'EQUAL'
            if index < len(combo_matches) - 1 and value_operator != 'EQUAL':
                connectors_safe = False
                break
            clauses.append({
                'operator': value_operator, 'field': reference['field'], 'value': '||'.join(values),
                'visit': reference.get('visit', ''), 'form': reference.get('form', ''),
                'group': reference.get('group', ''),
                'join_with_previous': join_with_previous,
            })
        if connectors_safe:
            target = clauses.pop()
            return {
                'target_field': target['field'],
                'target_visit': target.get('visit', ''),
                'target_form': target.get('form', ''),
                'target_group': target.get('group', ''),
                'comparison_operator': (
                    'VALUE_COMBINATION_NOT_EQUAL' if target['operator'] == 'NOT_EQUAL'
                    else 'VALUE_COMBINATION_EQUAL'
                ),
                'comparison_value': target['value'],
                'condition_field': clauses[0]['field'],
                'condition_value': clauses[0]['value'],
                'condition_clauses': clauses,
            }

    # 单字段枚举值核查。若后续还有“字段填写为…”则它是联合条件，不能截断为
    # 单字段规则；只有后续没有第二个取值字段时才安全构建。
    m = re.search(
        r'\[([^\]]+)\]\s*(填写不为|不应填写为|未填写为|填写为|写为|不为|填写)\s*'
        r'(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)',
        desc,
    )
    if m:
        tail = desc[m.end():]
        has_second_value_field = re.search(r'\[[^\]]+\]\s*(?:填写为|写为|填写|未填写为|不为)', tail)
        # XXXX 是 DVP 对日期/数值的占位描述，绝不是一个可写入 EDC 的枚举值；
        # 交给后续日期/区间模板处理。连续“或<值>”属于同一字段的多值枚举。
        first_value = m.group(3).strip()
        following_values = re.match(r'(?P<choices>(?:\s*或\s*(?:<|＜)\s*[^>＞]+\s*(?:>|＞))*)', tail)
        values = [first_value]
        if following_values:
            values.extend(re.findall(r'或\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)', following_values.group('choices')))
        if not has_second_value_field and all(value.strip().upper() not in {'XXXX', 'XXX'} for value in values):
            values = [value.strip() for value in values if value.strip()]
            if values:
                return {
                    'target_field': m.group(1).strip(),
                    'comparison_operator': (
                        'FIELD_NOT_EQUAL_VALUE'
                        if m.group(2) in ('填写不为', '不应填写为', '未填写为', '不为')
                        else 'FIELD_EQUAL_VALUE'
                    ),
                    'comparison_value': '||'.join(values),
                }
    # 多选/文本包含类。仅接受“包含/不包含”这两个明确词，避免把“填写为”
    # 或中文描述中的普通“含”误判为 RDMP include 函数。
    m = re.search(r'\[([^\]]+)\]\s*(不包含|未包含|包含)\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)', desc)
    if m:
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'NOT_INCLUDE' if m.group(2) in ('不包含', '未包含') else 'INCLUDE',
            'comparison_value': m.group(3).strip(),
        }
    # 数值在范围内：仅自动处理完整的数值上下限。范围内、范围外分别映射到
    # inRange/notInRange，不能根据“正常”一词推断医学临床意义。
    m = re.search(
        r'\[([^\]]+)\]\s*在\s*(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:至|到|[-~～])\s*'
        r'(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:正常)?范围内',
        desc,
    )
    if not m:
        m = re.search(
            r'\[([^\]]+)\]\s*在\s*(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:至|到|[-~～])\s*'
            r'(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:正常)?范围内',
            desc,
        )
    if m:
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'NUMBER_IN_RANGE',
            'comparison_value': m.group(2),
            'comparison_upper_value': m.group(3),
        }
    # 明确使用“前者较后者间隔天数”的 DVP 规范写法，避免把自然语言中的
    # “相差/前后”误判为日期方向。右侧字段支持既有跨访视引用格式。
    m = re.search(
        r'\[([^\]]+)\]\s*(?:较|与)\s*\[([^\]]+)\]\s*间隔(?:天数)?\s*'
        r'(大于|小于)\s*(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)',
        desc,
    )
    if m:
        right = _parse_comparison_reference(m.group(2).strip())
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'DATE_APART_GT' if m.group(3) == '大于' else 'DATE_APART_LT',
            'comparison_value': m.group(4),
            **right,
        }
    m = re.search(
        r'\[([^\]]+)\]\s*(?:较|与)\s*\[([^\]]+)\]\s*间隔(?:天数)?\s*不在\s*'
        r'(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:至|到|[-~～])\s*'
        r'(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)',
        desc,
    )
    if m:
        right = _parse_comparison_reference(m.group(2).strip())
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'DATE_APART_OUTSIDE_RANGE',
            'comparison_value': m.group(3),
            'comparison_upper_value': m.group(4),
            **right,
        }
    # 仅处理 DVP 明确使用“晚于 + 间隔 + 不在范围内”的时间范围外写法。
    # 与 dateApart 的自然日间隔不同，notTimeSerial 可指定小时、分钟或秒。
    m = re.search(
        r'\[([^\]]+)\]\s*晚于\s*\[([^\]]+)\]\s*(?:的)?\s*'
        r'(天|小时|时|分钟|分|秒|年|月|周)\s*(?:数|间隔)?\s*不在\s*'
        r'(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:至|到|[-~～])\s*'
        r'(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*范围内',
        desc,
    )
    if m:
        unit = {
            '天': 'dd', '小时': 'hh', '时': 'hh', '分钟': 'mm', '分': 'mm',
            '秒': 'ss', '年': 'yy', '月': 'MM', '周': 'ww',
        }[m.group(3)]
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'TIME_OUTSIDE_RANGE',
            'comparison_value': m.group(4),
            'comparison_upper_value': m.group(5),
            'comparison_time_unit': unit,
            **_parse_comparison_reference(m.group(2).strip()),
        }
    # 日期边界：允许 DVP 在字段与比较关系之间写“填写为<XXXX>”。偏移量明确
    # 为“参照字段 ± N 天”时，保留相对天数，后续通过 timeDiff 比较实现。
    # “填写为”后的日期占位符在一些 DVP 中为空，或被重复写成“填写为填写为”。
    # 比较对象仍须明确给出方括号字段，因此只放宽占位文本，不放宽字段边界。
    date_prefix = r'\[([^\]]+)\]\s*(?:(?:填写(?:为)?\s*){1,2}(?:(?:<[^>]*>|＜[^＞]*＞)\s*)?[，,]?\s*)?[，,]?\s*'
    m = re.search(date_prefix + r'(早于|晚于)\s*(?:本访视\s*)?\[([^\]]+)\]\s*([-+＋－])\s*(\d+(?:\.\d+)?)\s*天', desc)
    if m:
        offset = m.group(5)
        if m.group(4) in ('-', '－'):
            offset = f'-{offset}'
        right = _parse_comparison_reference(m.group(3).strip())
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'DATE_BEFORE_FIELD_OFFSET' if m.group(2) == '早于' else 'DATE_AFTER_FIELD_OFFSET',
            'comparison_value': offset,
            **right,
        }
    m = re.search(date_prefix + r'(早于|晚于)\s*(?:本访视\s*)?\[([^\]]+)\]', desc)
    if m:
        right = _parse_comparison_reference(m.group(3).strip())
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'DATE_BEFORE_FIELD' if m.group(2) == '早于' else 'DATE_AFTER_FIELD',
            **right,
        }
    # “不为同一天”只表达两个日期的日历日不相同，等价于 dateApart != 0。
    # 同样允许字段后出现 DVP 常用的“填写为<XXXX>”占位描述。
    m = re.search(date_prefix + r'(?:与\s*)?\[([^\]]+)\]\s*(?:不为|不是)\s*同一天', desc)
    if m:
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'DATE_NOT_SAME_DAY',
            **_parse_comparison_reference(m.group(2).strip()),
        }
    # “与 X 不一致”是 DVP 中常用的字段不等写法。两个字段均明确时，等价于
    # FIELD_NOT_EQUAL；“与实际情况不一致”没有第二字段，因而不会命中。
    m = re.search(r'\[([^\]]+)\]\s*[，,]?\s*(?:与\s*)?\[([^\]]+)\]\s*(?:不一致|不相同)', desc)
    if m:
        raw_target, raw_right = m.group(1).strip(), m.group(2).strip()
        target, right_ref = _parse_field_reference(raw_target), _parse_field_reference(raw_right)
        if not (_is_safe_field_reference(raw_target, target) and _is_safe_field_reference(raw_right, right_ref)):
            return {'_unsafe_template': '字段不一致比较的显式路径不完整'}
        return {
            'target_field': target['field'],
            'comparison_operator': 'FIELD_NOT_EQUAL',
            **_parse_comparison_reference(raw_right),
        }
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写)?\s*(大于|小于|>=|<=|≥|≤|>|<|＞|＜)\s*'
        r'(?:<|＜)?\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)?\s*(?:[^，,。；;\s]+)?',
        desc,
    )
    if m:
        operator = m.group(2)
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': (
                'NUMBER_GTE' if operator in ('>=', '≥') else
                'NUMBER_LTE' if operator in ('<=', '≤') else
                'NUMBER_GT' if operator in ('大于', '＞', '>') else 'NUMBER_LT'
            ),
            'comparison_value': m.group(3),
        }
    m = re.search(r'\[([^\]]+)\]\s*不在\s*(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)\s*(?:至|到|[-~～])\s*(?:<|＜)\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)', desc)
    if m:
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'NUMBER_OUTSIDE_RANGE',
            'comparison_value': m.group(2),
            'comparison_upper_value': m.group(3),
        }
    # 临床 DVP 常把区间写在方括号中并带单位，例如
    # “[收缩压]填写为<XXXX>，不在[90-140]mmHg范围内”。上下限均为显式数字，
    # 因而可安全映射为 inRange/notInRange，单位只是展示文字不参与计算。
    # “填写为<XXX>（cm），不在[140-200]（cm）范围内”这类写法中，单位
    # 会分别出现在占位值和区间之后。单位只用于展示，不能让它阻断已明确的
    # 数值边界识别；括号内容仍限制为不含句间分隔符，避免跨子句误匹配。
    unit_suffix = r'(?:\s*[（(][^）)，,。；;]*[）)])?'
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写(?:为)?\s*(?:<[^>]*>|＜[^＞]*＞)'
        + unit_suffix + r'\s*[，,]?\s*)?'
        + r'(不在|在)\s*[\[<＜（(]?\s*(-?\d+(?:\.\d+)?)\s*%?\s*(?:至|到|[-~～])\s*'
        + r'(-?\d+(?:\.\d+)?)\s*%?\s*[\]>＞）)]?' + unit_suffix + r'\s*[^，,。；;]*?范围内',
        desc,
    )
    if m:
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'NUMBER_OUTSIDE_RANGE' if m.group(2) == '不在' else 'NUMBER_IN_RANGE',
            'comparison_value': m.group(3),
            'comparison_upper_value': m.group(4),
        }
    return None


def _parse_field_reference(value: str) -> dict:
    """解析字段引用；省略路径时由当前 DVP 行的访视/表单补齐。

    简写 `[字段]` 继续按当前行访视/表单解析。`[表单][字段]` 标准化后可
    省略访视，且仅回落当前行访视；跨访视必须写成
    `[访视=...；表单=...；字段=...]`，缺少任一段即不猜测。
    """
    if not any(marker in value for marker in ('访视=', '表单=', '字段组=', '字段=')):
        return {'field': value}
    parts = {}
    for part in re.split(r'[；;]', value):
        if '=' not in part:
            continue
        key, content = part.split('=', 1)
        parts[key.strip()] = content.strip()
    field = parts.get('字段', '')
    visit = parts.get('访视', '')
    form = parts.get('表单', '')
    if not field or not form:
        return {'field': value}
    return {
        'field': field,
        'visit': visit,
        'form': form,
        'group': parts.get('字段组', ''),
    }


def _looks_like_visit_label(value: str) -> bool:
    """判断连续方括号路径的首段是否明确是访视，而不是普通表单名。

    访视名常写作 ``V2手术当天（0d）``、``V3 术后3天内（+3d）``，即 ``V`` 编号后
    直接跟汉字或空白。旧正则要求编号后必须跟分隔符，会漏掉 ``V2手术当天`` 这类
    编号后紧跟汉字、且不含“期/访视”字样的真实访视名，导致三段路径无法标准化。
    """
    text = (value or '').strip()
    return bool(re.match(r'^[Vv]\d+', text) or '访视' in text or '期' in text)


def _normalize_bracketed_field_paths(desc: str) -> str:
    """把 DVP 中明确写出的表单/访视字段路径标准化。

    四段、三段路径只有首段像访视时才转换；此外，紧接取值操作的三段
    ``[表单][字段组][字段]`` 可明确表示当前访视下的字段路径。二段路径也只在
    其后紧跟取值操作时解释为“当前访视的表单+字段”。因此不会把普通的“字段组+
    字段”静默绑定为另一张表单；找不到该表单时仍会在对象解析阶段安全失败。
    """
    def replace_four(match: re.Match) -> str:
        visit, form, group, field_name = (match.group(index).strip() for index in range(1, 5))
        if not _looks_like_visit_label(visit):
            return match.group(0)
        return f'[访视={visit}；表单={form}；字段组={group}；字段={field_name}]'

    def replace_three(match: re.Match) -> str:
        visit, form, field_name = (match.group(index).strip() for index in range(1, 4))
        if not _looks_like_visit_label(visit):
            return match.group(0)
        return f'[访视={visit}；表单={form}；字段={field_name}]'

    normalized = re.sub(r'\[([^\]]+)\]\s*\[([^\]]+)\]\s*\[([^\]]+)\]\s*\[([^\]]+)\]', replace_four, desc)
    normalized = re.sub(r'\[([^\]]+)\]\s*\[([^\]]+)\]\s*\[([^\]]+)\]', replace_three, normalized)

    def replace_form_group_field(match: re.Match) -> str:
        form, group, field_name = (match.group(index).strip() for index in range(1, 4))
        if any(marker in form for marker in ('访视=', '表单=', '字段组=', '字段=')):
            return match.group(0)
        return f'[表单={form}；字段组={group}；字段={field_name}]'

    # 非访视开头的三段路径只在第三段紧接明确取值操作时成立。这样
    # ``[表单][字段组][字段]填写为<值>`` 既保留字段组定位，也不会把普通的
    # 三个相邻字段引用误作跨表单路径。
    normalized = re.sub(
        r'\[([^\]]+)\]\s*\[([^\]]+)\]\s*\[([^\]]+)\]'
        r'(?=\s*(?:填写不为|未填写为|填写为|写为|不为|填写))',
        replace_form_group_field,
        normalized,
    )

    def replace_two(match: re.Match) -> str:
        form, field_name = (match.group(index).strip() for index in (1, 2))
        if any(marker in form for marker in ('访视=', '表单=', '字段组=', '字段=')):
            return match.group(0)
        return f'[表单={form}；字段={field_name}]'

    # 仅当二段引用立即进入“填写为/不为”等取值语句时才认为前段是表单名。
    normalized = re.sub(
        r'\[([^\]]+)\]\s*\[([^\]]+)\](?=\s*(?:填写不为|未填写为|填写为|写为|不为|填写))',
        replace_two,
        normalized,
    )

    def replace_named_problem_form(match: re.Match) -> str:
        prefix, form, field_name = match.group(1), match.group(2).strip(), match.group(3).strip()
        return f'{prefix}[表单={form}；字段={field_name}]'

    # “不良事件问题页[有无发生不良事件]”省略了前一个方括号。只接受表单名
    # 明确以“问题页”结尾且后续紧跟取值操作的写法，避免从普通自然语言猜路径。
    return re.sub(
        r'(^|[，,])\s*([\u4e00-\u9fffA-Za-z0-9（）()]+问题页)\s*\[([^\]]+)\](?=\s*(?:填写不为|未填写为|填写为|写为|不为|填写))',
        replace_named_problem_form,
        normalized,
    )


def _parse_comparison_reference(value: str) -> dict:
    """将通用字段引用适配到比较规则的历史字段名。"""
    reference = _parse_field_reference(value)
    return {
        'comparison_right_field': reference.get('field', ''),
        'comparison_right_visit': reference.get('visit', ''),
        'comparison_right_form': reference.get('form', ''),
        'comparison_right_group': reference.get('group', ''),
    }


def _apply_comparison_target_reference(comparison: dict) -> dict:
    """将比较目标字段的显式路径拆开，供推送时按目标所在位置解析。"""
    raw_target = str(comparison.get('target_field') or '').strip()
    reference = _parse_field_reference(raw_target)
    if not _is_safe_field_reference(raw_target, reference):
        return {'_unsafe_template': '比较目标字段的显式路径不完整'}
    comparison.update({
        'target_field': reference.get('field', ''),
        'target_visit': comparison.get('target_visit') or reference.get('visit', ''),
        'target_form': comparison.get('target_form') or reference.get('form', ''),
        'target_group': comparison.get('target_group') or reference.get('group', ''),
    })
    return comparison


def _is_safe_field_reference(raw_value: str, reference: dict) -> bool:
    """检查字段引用的边界；省略访视的表单路径只能回落当前 DVP 行。"""
    if not any(marker in raw_value for marker in ('访视=', '表单=', '字段组=', '字段=')):
        return bool(reference.get('field'))
    if '访视=' in raw_value:
        return bool(reference.get('visit') and reference.get('form') and reference.get('field'))
    return bool(reference.get('form') and reference.get('field'))


def classify_rows_with_llm(rows: list[DvpRow], *, rule_library_examples: list[dict] | None = None) -> list[ParsedCheck]:
    """使用大模型配置（OpenAI 兼容接口）对 DVP 条目进行分类。"""
    from models.llm_config_store import get_enabled_llm_config
    from services.llm_invoke import invoke_llm_chat

    if not rows:
        return []

    llm_config = get_enabled_llm_config()
    if not llm_config or not llm_config.get('api_key'):
        raise RuntimeError('未配置可用的大模型，请先在系统设置中添加并启用')

    prompt = _build_classify_prompt(rows, rule_library_examples)
    messages = [
        {'role': 'system', 'content': _CLASSIFY_SYSTEM_PROMPT},
        {'role': 'user', 'content': prompt},
    ]
    # 分类是交互式流程的一部分。上游模型偶发长时间不返回时，不能让整个
    # DVP 解析永久停在首批；调用方会在此异常后降级为本地确定性分类。
    result = invoke_llm_chat(llm_config, messages, max_tokens=4096, timeout=45)
    if not result.get('success'):
        raise RuntimeError(result.get('error') or '大模型调用失败')

    items = _extract_json_array(result.get('message', ''))

    by_seq: dict[str, dict] = {}
    for i, it in enumerate(items):
        seq_key = str(_normalize_seq(it.get('seq'), i + 1))
        by_seq[seq_key] = it
        by_seq[str(i + 1)] = it

    results: list[ParsedCheck] = []
    for i, row in enumerate(rows):
        if row.source_kind == 'DYNAMIC_RULE':
            results.append(_fallback_classify(row))
            continue
        seq = _normalize_seq(row.seq, i + 1)
        base = {
            'dvp_row': {
                'seq': seq,
                'check_id': row.check_id,
                'visit': row.visit,
                'form_name': row.form_name,
                'field_label': row.field_label,
                'related_fields': row.related_fields,
                'query_desc': row.query_desc,
                'check_method': row.check_method,
                'source_kind': row.source_kind,
                'activation_target_visit': row.activation_target_visit,
                'activation_target_form': row.activation_target_form,
                'activation_target_field': row.activation_target_field,
                'row_index': row.row_index,
            }
        }
        derived = _extract_derived_calculation(row)
        if derived:
            results.append(ParsedCheck(
                check_type=derived['check_type'],
                check_type_label=CHECK_TYPE_LABELS_MAP[derived['check_type']],
                target_field=derived['target_field'],
                derived_function=derived['derived_function'],
                derived_input_fields=derived['derived_input_fields'],
                derived_expression=derived.get('derived_expression', []),
                needs_manual=False,
                confidence='high',
                **base,
            ))
            continue
        item = by_seq.get(str(seq)) or (items[i] if i < len(items) and len(items) == len(rows) else None)

        if not item:
            results.append(ParsedCheck(
                check_type='CUSTOM',
                check_type_label='自定义逻辑核查',
                target_field='',
                needs_manual=True,
                manual_reason='LLM 未返回该条分类结果，无法从质疑描述解析表达式字段',
                confidence='low',
                **base,
            ))
            continue

        check_type = str(item.get('check_type', 'CUSTOM')).upper()
        if check_type not in CHECK_TYPE_LABELS_MAP:
            check_type = 'CUSTOM'

        target_field = item.get('target_field') or ''
        target_visit = target_form = target_group = ''
        condition_field = item.get('condition_field') or ''
        condition_value = item.get('condition_value') or ''
        lab_normal_range_field = ''
        lab_use_not_lb = False
        lab_condition_operator = 'NOT_EQUAL'
        condition_clauses = []
        needs_manual = bool(item.get('needs_manual', check_type in ('COMPARISON', 'CUSTOM')))
        manual_reason = item.get('manual_reason') or ''
        confidence = item.get('confidence') or 'medium'
        target_from_fallback = False

        # 比较类优先使用确定性正则补全操作数。对明确模板不依赖 LLM 的初始分类，
        # 否则 LLM 将“日期+时间”归到 CUSTOM 时会丢失可自动构建的结构。
        comparison = _regex_extract_comparison_from_desc(row.query_desc)
        if comparison:
            comparison = _apply_comparison_target_reference(comparison)
            if comparison.get('_unsafe_template'):
                check_type = 'CUSTOM'
                target_field = ''
                needs_manual = True
                manual_reason = comparison['_unsafe_template']
                comparison_operator = comparison_right_field = comparison_right_visit = comparison_right_form = comparison_right_group = ''
                comparison_left_auxiliary_field = comparison_left_auxiliary_visit = comparison_left_auxiliary_form = ''
                comparison_right_auxiliary_field = comparison_right_auxiliary_visit = comparison_right_auxiliary_form = ''
                comparison_value = comparison_upper_value = comparison_time_unit = ''
            else:
                check_type = 'COMPARISON'
                target_field = comparison['target_field']
                target_visit = comparison.get('target_visit', '')
                target_form = comparison.get('target_form', '')
                target_group = comparison.get('target_group', '')
                comparison_operator = comparison['comparison_operator']
                comparison_right_field = comparison.get('comparison_right_field', '')
                comparison_right_visit = comparison.get('comparison_right_visit', '')
                comparison_right_form = comparison.get('comparison_right_form', '')
                comparison_right_group = comparison.get('comparison_right_group', '')
                comparison_left_auxiliary_field = comparison.get('comparison_left_auxiliary_field', '')
                comparison_left_auxiliary_visit = comparison.get('comparison_left_auxiliary_visit', '')
                comparison_left_auxiliary_form = comparison.get('comparison_left_auxiliary_form', '')
                comparison_right_auxiliary_field = comparison.get('comparison_right_auxiliary_field', '')
                comparison_right_auxiliary_visit = comparison.get('comparison_right_auxiliary_visit', '')
                comparison_right_auxiliary_form = comparison.get('comparison_right_auxiliary_form', '')
                comparison_value = comparison.get('comparison_value', '')
                comparison_upper_value = comparison.get('comparison_upper_value', '')
                comparison_time_unit = comparison.get('comparison_time_unit', '')
                needs_manual = False
                manual_reason = ''
        else:
            comparison_operator = comparison_right_field = comparison_right_visit = comparison_right_form = comparison_right_group = ''
            comparison_left_auxiliary_field = comparison_left_auxiliary_visit = comparison_left_auxiliary_form = ''
            comparison_right_auxiliary_field = comparison_right_auxiliary_visit = comparison_right_auxiliary_form = ''
            comparison_value = comparison_upper_value = comparison_time_unit = ''

        # 实验室规则完全由质疑描述中的两个对象字段决定；LLM 只作为辅助，不能
        # 用默认“正常值范围”覆盖实际 DVP 写出的“参考范围”等字段。
        lab_rx = _regex_extract_lab_from_desc(row.query_desc)
        if lab_rx:
            check_type = 'LAB'
            target_field = lab_rx['target_field']
            condition_field = lab_rx['condition_field']
            condition_value = lab_rx['condition_value']
            if lab_rx.get('second_clinical_value'):
                condition_value = f"{condition_value}||{lab_rx['second_clinical_value']}"
            lab_normal_range_field = lab_rx.get('normal_range_field', '')
            lab_use_not_lb = bool(lab_rx.get('use_not_lb'))
            lab_condition_operator = lab_rx.get('condition_operator', 'NOT_EQUAL')
            needs_manual = False
            manual_reason = ''
            confidence = 'high'

        activation_rx = _regex_extract_activation_from_desc(row.query_desc)
        if activation_rx and activation_rx.get('check_type') in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
            check_type = activation_rx['check_type']
            target_field = activation_rx['target_field']
            condition_field = activation_rx['condition_field']
            condition_value = activation_rx['condition_value']
            condition_clauses = activation_rx['condition_clauses']
            activation_target_type = activation_rx['activation_target_type']
            activation_targets = activation_rx['activation_targets']
            activation_target_visits = activation_rx['activation_target_visits']
            activation_target_forms = activation_rx['activation_target_forms']
            activation_target_groups = activation_rx['activation_target_groups']
            activation_excluded_forms = activation_rx.get('activation_excluded_forms', [])
            needs_manual = False
            manual_reason = ''
            confidence = 'high'
        else:
            activation_target_type = ''
            activation_targets = []
            activation_target_visits = []
            activation_target_forms = []
            activation_target_groups = []
            activation_excluded_forms = []

        # 对明确 DVP 模板以确定性解析结果为准；LLM 不应丢失跨访视路径、
        # INCLUDE 或多个 AND 条件的结构信息。
        required_rx = _regex_extract_from_desc(row.query_desc)
        if required_rx and required_rx.get('check_type') == 'CONDITIONAL_REQUIRED':
            check_type = 'CONDITIONAL_REQUIRED'
            target_field = required_rx['target_field']
            condition_field = required_rx.get('condition_field', '')
            condition_value = required_rx.get('condition_value', '')
            condition_clauses = required_rx.get('condition_clauses', [])
            needs_manual = False
            manual_reason = ''
            confidence = 'high'
        elif required_rx and required_rx.get('check_type') == 'CUSTOM':
            # LLM 即使误判为 REQUIRED，也不能绕过确定性解析发现的歧义条件。
            check_type = 'CUSTOM'
            target_field = required_rx.get('target_field', '')
            needs_manual = True
            manual_reason = required_rx.get('manual_reason') or '条件写法无法安全解析'
            confidence = 'low'

        if _is_intable_activation(row) and check_type == 'CONDITIONAL_REQUIRED' and target_field and condition_clauses:
            check_type = 'INTABLE_ACTIVATION'
            activation_target_type = 'FIELD'
            activation_targets = [target_field]
            activation_target_visits = ['']
            activation_target_forms = ['']
            activation_target_groups = ['']
            activation_excluded_forms = []
            needs_manual = False
            manual_reason = ''
            confidence = 'high'

        # 兜底抽取：LLM 未产出目标字段时，先从质疑描述正则抽取；
        # 仍为空的 REQUIRED 条目退化为核查变量标签（该列即被核查的 RDMP 字段，必填目标=它）。
        if not target_field and row.query_desc:
            rx = _regex_extract_from_desc(row.query_desc)
            if rx and rx.get('target_field'):
                target_field = rx['target_field']
                target_from_fallback = True
                if check_type == 'CONDITIONAL_REQUIRED':
                    condition_field = condition_field or rx.get('condition_field', '')
                    condition_value = condition_value or rx.get('condition_value', '')
                    condition_clauses = condition_clauses or rx.get('condition_clauses', [])
            # 实验室核查兜底
            if not target_field:
                lab_rx = _regex_extract_lab_from_desc(row.query_desc)
                if lab_rx and lab_rx.get('target_field'):
                    target_field = lab_rx['target_field']
                    condition_field = condition_field or lab_rx['condition_field']
                    cv = lab_rx['condition_value']
                    if lab_rx.get('second_clinical_value'):
                        cv = f"{cv}||{lab_rx['second_clinical_value']}"
                    condition_value = condition_value or cv
                    lab_normal_range_field = lab_normal_range_field or lab_rx.get('normal_range_field', '')
                    lab_use_not_lb = bool(lab_rx.get('use_not_lb'))
                    lab_condition_operator = lab_rx.get('condition_operator', 'NOT_EQUAL')
                    target_from_fallback = True
        if not target_field and check_type == 'REQUIRED' and row.field_label:
            target_field = row.field_label
            target_from_fallback = True

        # 兜底已定位目标字段 → 可自动生成表达式（不再强制人工）
        if target_from_fallback and target_field:
            if check_type == 'REQUIRED' or (condition_field and condition_value):
                needs_manual = False
                manual_reason = ''
                confidence = 'low'
            else:
                needs_manual = True
                manual_reason = '目标字段已定位，但条件字段/条件值需人工确认'

        if check_type == 'REQUIRED' and not target_field:
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述解析目标字段'
        if check_type == 'CONDITIONAL_REQUIRED' and (
            not target_field or not condition_field or (not condition_value and not condition_clauses)
        ):
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述完整解析目标字段、条件字段或条件值'
        if check_type == 'LAB' and (not target_field or not condition_field or not condition_value):
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述完整解析检查结果、临床评估或临床评估期望值'

        results.append(ParsedCheck(
            check_type=check_type,
            check_type_label=CHECK_TYPE_LABELS_MAP[check_type],
            target_field=target_field,
            target_visit=target_visit,
            target_form=target_form,
            target_group=target_group,
            condition_field=condition_field,
            condition_value=condition_value,
            lab_normal_range_field=lab_normal_range_field,
            lab_use_not_lb=lab_use_not_lb,
            lab_condition_operator=lab_condition_operator,
            condition_clauses=condition_clauses,
            comparison_operator=comparison_operator,
            comparison_right_field=comparison_right_field,
            comparison_right_visit=comparison_right_visit,
            comparison_right_form=comparison_right_form,
            comparison_right_group=comparison_right_group,
            comparison_left_auxiliary_field=comparison_left_auxiliary_field,
            comparison_left_auxiliary_visit=comparison_left_auxiliary_visit,
            comparison_left_auxiliary_form=comparison_left_auxiliary_form,
            comparison_right_auxiliary_field=comparison_right_auxiliary_field,
            comparison_right_auxiliary_visit=comparison_right_auxiliary_visit,
            comparison_right_auxiliary_form=comparison_right_auxiliary_form,
            activation_target_type=activation_target_type,
            activation_targets=activation_targets,
            activation_target_visits=activation_target_visits,
            activation_target_forms=activation_target_forms,
            activation_target_groups=activation_target_groups,
            activation_excluded_forms=activation_excluded_forms,
            comparison_value=comparison_value,
            comparison_upper_value=comparison_upper_value,
            comparison_time_unit=comparison_time_unit,
            needs_manual=needs_manual,
            manual_reason=manual_reason,
            confidence=confidence,
            **base,
        ))

    return results


def classify_rows_with_llm_batched(
    rows: list[DvpRow], batch_size: int = 30, on_progress=None, *, rule_library_examples: list[dict] | None = None,
):
    """分批调用 LLM 分类，支持进度回调。

    on_progress: 回调函数，签名为 (completed, total)
    """
    if not rows:
        return []

    total = len(rows)
    all_results: list[ParsedCheck] = []
    for start in range(0, total, batch_size):
        batch = rows[start:start + batch_size]
        batch_results = classify_rows_with_llm(batch, rule_library_examples=rule_library_examples)
        all_results.extend(batch_results)
        if on_progress:
            on_progress(len(all_results), total)

    return all_results
