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
    '适用访视': 'visit',
    '数据库名称（表单名）': 'form_name',
    '数据库名称\n（表单名）': 'form_name',
    '核查变量标签': 'field_label',
    '核查变\n量标签': 'field_label',
    '核查内容': 'check_content',
    '质疑描述': 'query_desc',
    '核查方式': 'check_method',
}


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
    ws = wb[wb.sheetnames[0]]
    raw_rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if not raw_rows:
        return []

    headers = [str(c).strip() if c is not None else '' for c in raw_rows[0]]
    col_map = _normalize_columns(headers)

    rows: list[DvpRow] = []
    for idx, record in enumerate(raw_rows[1:]):
        row_num = idx + 1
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
            row_index=idx + 2,
        )
        if not row.query_desc and not row.field_label:
            continue
        if not row.query_desc:
            raise ValueError(f'DVP 第 {row.row_index} 行缺少质疑描述，无法生成逻辑规则')
        rows.append(row)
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

    # 正则兜底：即便 LLM/Cursor 不可用，[字段]缺失 / [条件]为<值>，[字段]缺失 / 实验室判定 仍可确定性分类
    rx = _regex_extract_from_desc(row.query_desc)
    if rx and rx.get('target_field'):
        ct = rx['check_type']
        cf = rx.get('condition_field', '')
        cv = rx.get('condition_value', '')
        if ct == 'CONDITIONAL_REQUIRED' and (not cf or not cv):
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
            needs_manual=False,
            manual_reason='',
            confidence='medium',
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
    # 条件必填（兼容「为<值>」「填写为值」）
    m = re.search(r'\[([^\]]+)\]\s*(?:为|填写为)\s*(.+?)\s*[，,]\s*\[([^\]]+)\]\s*缺失', desc)
    if m:
        cond_field = m.group(1).strip()
        cond_val = m.group(2).strip().strip('<>（）()').strip()
        target = m.group(3).strip()
        if target:
            return {
                'check_type': 'CONDITIONAL_REQUIRED',
                'target_field': target,
                'condition_field': cond_field,
                'condition_value': cond_val,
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
        needs_manual = bool(item.get('needs_manual', check_type in ('COMPARISON', 'CUSTOM')))
        manual_reason = item.get('manual_reason') or ''
        confidence = item.get('confidence') or 'medium'
        target_from_fallback = False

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
        if check_type == 'CONDITIONAL_REQUIRED' and (not target_field or not condition_field or not condition_value):
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述完整解析目标字段、条件字段或条件值'
        if check_type == 'LAB' and (not target_field or not condition_field or not condition_value):
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述完整解析检查结果、临床评估或临床评估期望值'

        results.append(ParsedCheck(
            check_type=check_type,
            check_type_label=item.get('check_type_label') or CHECK_TYPE_LABELS_MAP[check_type],
            target_field=target_field,
            condition_field=condition_field,
            condition_value=condition_value,
            needs_manual=needs_manual,
            manual_reason=manual_reason,
            confidence=item.get('confidence') or 'medium',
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
