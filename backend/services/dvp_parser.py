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


def _find_dvp_sheet_and_header(workbook):
    """定位真正的 DVP 数据页和标题行。

    临床 DVP 通常包含封面、版本记录、签署页等；数据页也经常在标题上方保留
    一到两行说明。因此不能假定“第一个工作表的第一行就是表头”。只接受命中
    多个 DVP 标准列、且包含质疑描述列的行，避免把封面文字误识别为数据。
    """
    known = set(COLUMN_ALIASES.values())
    for ws in workbook.worksheets:
        for row_number, row in enumerate(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 30), values_only=True), start=1):
            headers = [str(cell).strip() if cell is not None else '' for cell in row]
            mapped = set(_normalize_columns(headers).values())
            if 'query_desc' in mapped and len(mapped & known) >= 4:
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
    row_index: int = 0
    parse_errors: list = field(default_factory=list)


@dataclass
class ParsedCheck:
    check_type: str
    check_type_label: str
    target_field: str
    condition_field: str = ''
    condition_value: str = ''
    # 实验室函数的参考范围字段。必须使用 DVP/质疑描述中的实际字段名，不能写死。
    lab_normal_range_field: str = ''
    # 条件必填的标准化子句；每个子句可携带显式访视/表单引用。
    condition_clauses: list[dict] = field(default_factory=list)
    comparison_operator: str = ''
    comparison_right_field: str = ''
    comparison_right_visit: str = ''
    comparison_right_form: str = ''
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


def parse_dvp_excel(file_path: str) -> dict:
    rows = read_dvp_rows(file_path)
    return classify_dvp_rows(rows)


def read_dvp_rows(file_path: str) -> list[DvpRow]:
    """仅读取 Excel 并返回 DvpRow 列表，不进行 LLM 分类。"""
    wb = load_workbook(file_path, read_only=True, data_only=True)
    ws, header_row, headers = _find_dvp_sheet_and_header(wb)
    if not headers:
        wb.close()
        return []
    col_map = _normalize_columns(headers)

    rows: list[DvpRow] = []
    for excel_row_index, record in enumerate(ws.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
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
            row_index=excel_row_index,
        )
        if not row.query_desc and not row.field_label:
            continue
        if not row.query_desc:
            raise ValueError(f'DVP 第 {row.row_index} 行缺少质疑描述，无法生成逻辑规则')
        rows.append(row)
    wb.close()
    return rows


def classify_dvp_rows(rows: list[DvpRow], *, on_progress=None) -> dict:
    """对 DvpRow 列表进行分类，支持进度回调。"""
    if not rows:
        return {'total_rows': 0, 'type_stats': {}, 'classification_source': 'none', 'classification_error': '空文件', 'rows': [], 'parsed_checks': []}

    classification_source = 'llm'
    classification_error = ''
    try:
        parsed_checks = classify_rows_with_llm_batched(rows, batch_size=10, on_progress=on_progress)
    except Exception as llm_exc:
        classification_error = f'LLM 分类失败: {llm_exc}'
        try:
            from services.cursor_agent_service import classify_rows_with_cursor, CursorNotConfiguredError
            parsed_checks = classify_rows_with_cursor(rows)
            classification_source = 'cursor_sdk'
            classification_error = f'LLM 不可用已降级为 Cursor SDK（{llm_exc}）'
        except CursorNotConfiguredError as exc:
            classification_source = 'fallback'
            classification_error = f'LLM 和 Cursor 均不可用: {exc}'
            parsed_checks = [_fallback_classify(row, classification_error) for row in rows]
        except Exception as exc:
            classification_source = 'fallback'
            classification_error = f'LLM 和 Cursor 均失败: {exc}'
            parsed_checks = [_fallback_classify(row, classification_error) for row in rows]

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


def _fallback_classify(row: DvpRow, reason: str = '') -> ParsedCheck:
    """Cursor 不可用时的最小兜底（仅处理空内容）"""
    fallback_reason = reason or 'Cursor AI 分类不可用，请检查超级管理中的 API Key 与网络连接'
    base = {
        'dvp_row': {
            'seq': row.seq,
            'check_id': row.check_id,
            'visit': row.visit,
            'form_name': row.form_name,
            'field_label': row.field_label,
            'query_desc': row.query_desc,
            'check_method': row.check_method,
            'row_index': row.row_index,
        }
    }
    if not row.query_desc:
        raise ValueError(f'DVP 第 {row.row_index} 行缺少质疑描述，无法生成逻辑规则')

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
            needs_manual=False,
            manual_reason='',
            confidence='medium',
            **base,
        )

    comparison_rx = _regex_extract_comparison_from_desc(row.query_desc)
    if comparison_rx:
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


# ---------- LLM 分类（OpenAI 兼容接口，如火山引擎） ----------

CHECK_TYPE_LABELS_MAP = {
    'REQUIRED': '必填核查',
    'CONDITIONAL_REQUIRED': '条件必填核查',
    'COMPARISON': '比较/范围核查',
    'LAB': '实验室核查',
    'INTABLE_ACTIVATION': '表内激活',
    'DYNAMIC_ACTIVATION': '动态激活',
    'CUSTOM': '自定义逻辑核查',
}


def _build_classify_prompt(rows: list[DvpRow]) -> str:
    payload = [
        {
            'seq': _normalize_seq(row.seq, i + 1),
            'visit': row.visit,
            'form_name': row.form_name,
            'field_label': row.field_label,
            'query_desc': row.query_desc,
        }
        for i, row in enumerate(rows)
    ]
    return f'请对以下 DVP 核查条目进行分类：\n{json.dumps(payload, ensure_ascii=False, indent=2)}'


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
    """解析条件必填的一个明确子句，不推断省略的字段路径。"""
    m = re.fullmatch(r'\[([^\]]+)\]\s*(填写为|为|不为空|包含|不包含|未包含)\s*(.*)', text.strip())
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
        '包含': 'INCLUDE', '不包含': 'NOT_INCLUDE', '未包含': 'NOT_INCLUDE',
    }[operator_text]
    if operator != 'NOT_NA' and not tail:
        return None
    values = [value.strip() for value in re.findall(r'<([^>＞]+)>', tail) if value.strip()]
    # “不包含 A 或 B”在自然语言中存在“任一不包含”与“两个均不包含”两种
    # 语义，不能靠 OR/AND 猜测；要求拆成两条规则或人工处理。
    if operator == 'NOT_INCLUDE' and len(values) > 1:
        return None
    value = '||'.join(values) if len(values) > 1 else (values[0] if values else tail.strip('<>（）() '))
    if operator != 'NOT_NA' and not value:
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
    # 匹配实验室核查模式：
    # [检查结果]填写在/不在[正常值范围]内/外，[临床意义]填写不为<值1>或<值2>
    m = re.search(
        r'\[([^\]]+)\]\s*填写\s*(不在|不在|在)\s*\[([^\]]+)\]\s*(?:内|外)\s*[，,]\s*'
        r'\[([^\]]+)\]\s*填写\s*(?:不为|不为)\s*(?:<|&lt;)([^>]+)(?:>|&gt;)',
        desc
    )
    if not m:
        return None
    inspect_result = m.group(1).strip()      # 检查结果
    in_or_out = m.group(2).strip()            # "在" 或 "不在"
    normal_range = m.group(3).strip()         # 正常值范围
    clinical_field = m.group(4).strip()       # 临床意义
    clinical_value = m.group(5).strip()       # 期望值（如 "正常"）

    # 检查是否有 "或<值2>" 的第二个值
    second_value = ''
    m2 = re.search(r'(?:>|&gt;)\s*或\s*(?:<|&lt;)([^>]+)(?:>|&gt;)', desc)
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
        'second_clinical_value': second_value,
    }


def _regex_extract_comparison_from_desc(desc: str) -> dict | None:
    """解析可安全模板化的日期/时间与数值比较写法。

    仅处理明确的两个字段比较或确定数值阈值；访视窗、单位换算、跨访视路径等
    缺少结构信息的写法不在这里猜测。
    """
    if not desc:
        return None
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
    # 两字段比较。仅匹配两个明确字段引用；数值差值表达式已在上方优先处理，
    # 避免把 ``A != B - C`` 错识别为普通字段比较。
    m = re.search(r'\[([^\]]+)\]\s*(?:填写)?\s*(不等于|等于|大于|小于)\s*\[([^\]]+)\]', desc)
    if m:
        raw_target, raw_right = m.group(1).strip(), m.group(3).strip()
        target, right_ref = _parse_field_reference(raw_target), _parse_field_reference(raw_right)
        if not (_is_safe_field_reference(raw_target, target) and _is_safe_field_reference(raw_right, right_ref)):
            return {'_unsafe_template': '字段相等/不等比较的显式路径不完整'}
        return {
            'target_field': target['field'],
            'comparison_operator': {
                '不等于': 'FIELD_NOT_EQUAL',
                '等于': 'FIELD_EQUAL',
                '大于': 'FIELD_GREATER_THAN',
                '小于': 'FIELD_LESS_THAN',
            }[m.group(2)],
            **_parse_comparison_reference(raw_right),
        }
    # 同表单多字段取值组合。只有整句从字段引用开始、字段之间只有连接词时，
    # 才能确信全部字段沿用当前 DVP 行表单；如“既往病史[字段]...”这类自然
    # 语言跨表前缀不自动推断其表单。
    combo_matches = list(re.finditer(
        r'\[([^\]]+)\]\s*(填写为|写为|填写)\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)'
        r'(?P<choices>(?:\s*或\s*(?:<|＜)\s*[^>＞]+\s*(?:>|＞))*)',
        desc,
    ))
    if len(combo_matches) >= 2 and not desc[:combo_matches[0].start()].strip():
        connectors_safe = True
        clauses = []
        for index, match in enumerate(combo_matches):
            if index:
                connector = desc[combo_matches[index - 1].end():match.start()]
                if not re.fullmatch(r'\s*[，,、且并且]+\s*', connector):
                    connectors_safe = False
                    break
            values = [match.group(3).strip()]
            values.extend(re.findall(r'或\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)', match.group('choices')))
            if not all(values) or any(value.upper() in {'XXXX', 'XXX'} for value in values):
                connectors_safe = False
                break
            clauses.append({'operator': 'EQUAL', 'field': match.group(1).strip(), 'value': '||'.join(values)})
        if connectors_safe:
            target = clauses.pop()
            return {
                'target_field': target['field'],
                'comparison_operator': 'VALUE_COMBINATION_EQUAL',
                'comparison_value': target['value'],
                'condition_field': clauses[0]['field'],
                'condition_value': clauses[0]['value'],
                'condition_clauses': clauses,
            }

    # 单字段枚举值核查。若后续还有“字段填写为…”则它是联合条件，不能截断为
    # 单字段规则；只有后续没有第二个取值字段时才安全构建。
    m = re.search(r'\[([^\]]+)\]\s*(填写为|写为|填写|未填写为|不为)\s*(?:<|＜)\s*([^>＞]+)\s*(?:>|＞)', desc)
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
                    'comparison_operator': 'FIELD_NOT_EQUAL_VALUE' if m.group(2) in ('未填写为', '不为') else 'FIELD_EQUAL_VALUE',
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
    # 日期边界：允许 DVP 在字段与比较关系之间写“填写为<XXXX>”。偏移量明确
    # 为“参照字段 ± N 天”时，保留相对天数，后续通过 timeDiff 比较实现。
    date_prefix = r'\[([^\]]+)\]\s*(?:填写(?:为)?\s*(?:<[^>]*>|＜[^＞]*＞)\s*[，,]?\s*)?'
    m = re.search(date_prefix + r'(早于|晚于)\s*\[([^\]]+)\]\s*([-+＋－])\s*(\d+(?:\.\d+)?)\s*天', desc)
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
    m = re.search(date_prefix + r'(早于|晚于)\s*\[([^\]]+)\]', desc)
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
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写)?\s*(大于|小于|＞|＜|>=|<=|≥|≤)\s*'
        r'(?:<|＜)?\s*(-?\d+(?:\.\d+)?)\s*(?:>|＞)?\s*(?:[^，,。；;\s]+)?',
        desc,
    )
    if m:
        operator = m.group(2)
        return {
            'target_field': m.group(1).strip(),
            'comparison_operator': 'NUMBER_GT' if operator in ('大于', '＞', '>') else 'NUMBER_LT',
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
    m = re.search(
        r'\[([^\]]+)\]\s*(?:填写(?:为)?\s*(?:<[^>]*>|＜[^＞]*＞)\s*[，,]?\s*)?'
        r'(不在|在)\s*[\[<＜]?\s*(-?\d+(?:\.\d+)?)\s*(?:至|到|[-~～])\s*'
        r'(-?\d+(?:\.\d+)?)\s*[\]>＞]?\s*[^，,。；;]*?范围内',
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

    简写 `[字段]` 继续按当前行访视/表单解析；跨访视必须写成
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
    if not field or not visit or not form:
        return {'field': value}
    return {
        'field': field,
        'visit': visit,
        'form': form,
        'group': parts.get('字段组', ''),
    }


def _parse_comparison_reference(value: str) -> dict:
    """将通用字段引用适配到比较规则的历史字段名。"""
    reference = _parse_field_reference(value)
    return {
        'comparison_right_field': reference.get('field', ''),
        'comparison_right_visit': reference.get('visit', ''),
        'comparison_right_form': reference.get('form', ''),
    }


def _is_safe_field_reference(raw_value: str, reference: dict) -> bool:
    """显式路径引用必须同时携带访视、表单、字段；简写字段才可回落当前 DVP 行。"""
    if not any(marker in raw_value for marker in ('访视=', '表单=', '字段组=', '字段=')):
        return bool(reference.get('field'))
    return bool(reference.get('visit') and reference.get('form') and reference.get('field'))


def classify_rows_with_llm(rows: list[DvpRow]) -> list[ParsedCheck]:
    """使用大模型配置（OpenAI 兼容接口）对 DVP 条目进行分类。"""
    from models.llm_config_store import get_enabled_llm_config
    from services.llm_invoke import invoke_llm_chat

    if not rows:
        return []

    llm_config = get_enabled_llm_config()
    if not llm_config or not llm_config.get('api_key'):
        raise RuntimeError('未配置可用的大模型，请先在系统设置中添加并启用')

    prompt = _build_classify_prompt(rows)
    messages = [
        {'role': 'system', 'content': _CLASSIFY_SYSTEM_PROMPT},
        {'role': 'user', 'content': prompt},
    ]
    result = invoke_llm_chat(llm_config, messages, max_tokens=4096, timeout=300)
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
        seq = _normalize_seq(row.seq, i + 1)
        base = {
            'dvp_row': {
                'seq': seq,
                'check_id': row.check_id,
                'visit': row.visit,
                'form_name': row.form_name,
                'field_label': row.field_label,
                'query_desc': row.query_desc,
                'check_method': row.check_method,
                'row_index': row.row_index,
            }
        }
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
        condition_field = item.get('condition_field') or ''
        condition_value = item.get('condition_value') or ''
        lab_normal_range_field = ''
        condition_clauses = []
        needs_manual = bool(item.get('needs_manual', check_type in ('COMPARISON', 'CUSTOM')))
        manual_reason = item.get('manual_reason') or ''
        confidence = item.get('confidence') or 'medium'
        target_from_fallback = False

        # 比较类优先使用确定性正则补全操作数。对明确模板不依赖 LLM 的初始分类，
        # 否则 LLM 将“日期+时间”归到 CUSTOM 时会丢失可自动构建的结构。
        comparison = _regex_extract_comparison_from_desc(row.query_desc)
        if comparison:
            if comparison.get('_unsafe_template'):
                check_type = 'CUSTOM'
                target_field = ''
                needs_manual = True
                manual_reason = comparison['_unsafe_template']
                comparison_operator = comparison_right_field = comparison_right_visit = comparison_right_form = ''
                comparison_left_auxiliary_field = comparison_left_auxiliary_visit = comparison_left_auxiliary_form = ''
                comparison_right_auxiliary_field = comparison_right_auxiliary_visit = comparison_right_auxiliary_form = ''
                comparison_value = comparison_upper_value = ''
            else:
                check_type = 'COMPARISON'
                target_field = comparison['target_field']
                comparison_operator = comparison['comparison_operator']
                comparison_right_field = comparison.get('comparison_right_field', '')
                comparison_right_visit = comparison.get('comparison_right_visit', '')
                comparison_right_form = comparison.get('comparison_right_form', '')
                comparison_left_auxiliary_field = comparison.get('comparison_left_auxiliary_field', '')
                comparison_left_auxiliary_visit = comparison.get('comparison_left_auxiliary_visit', '')
                comparison_left_auxiliary_form = comparison.get('comparison_left_auxiliary_form', '')
                comparison_right_auxiliary_field = comparison.get('comparison_right_auxiliary_field', '')
                comparison_right_auxiliary_visit = comparison.get('comparison_right_auxiliary_visit', '')
                comparison_right_auxiliary_form = comparison.get('comparison_right_auxiliary_form', '')
                comparison_value = comparison.get('comparison_value', '')
                comparison_upper_value = comparison.get('comparison_upper_value', '')
                needs_manual = False
                manual_reason = ''
        else:
            comparison_operator = comparison_right_field = comparison_right_visit = comparison_right_form = ''
            comparison_left_auxiliary_field = comparison_left_auxiliary_visit = comparison_left_auxiliary_form = ''
            comparison_right_auxiliary_field = comparison_right_auxiliary_visit = comparison_right_auxiliary_form = ''
            comparison_value = comparison_upper_value = ''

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
            condition_field=condition_field,
            condition_value=condition_value,
            lab_normal_range_field=lab_normal_range_field,
            condition_clauses=condition_clauses,
            comparison_operator=comparison_operator,
            comparison_right_field=comparison_right_field,
            comparison_right_visit=comparison_right_visit,
            comparison_right_form=comparison_right_form,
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
            needs_manual=needs_manual,
            manual_reason=manual_reason,
            confidence=confidence,
            **base,
        ))

    return results


def classify_rows_with_llm_batched(rows: list[DvpRow], batch_size: int = 30, on_progress=None):
    """分批调用 LLM 分类，支持进度回调。

    on_progress: 回调函数，签名为 (completed, total)
    """
    if not rows:
        return []

    total = len(rows)
    all_results: list[ParsedCheck] = []
    for start in range(0, total, batch_size):
        batch = rows[start:start + batch_size]
        batch_results = classify_rows_with_llm(batch)
        all_results.extend(batch_results)
        if on_progress:
            on_progress(len(all_results), total)

    return all_results
