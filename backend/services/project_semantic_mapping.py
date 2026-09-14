"""经项目结构证实的 DVP 业务词到 CRF 字段映射。

这里不是模糊匹配词典。每一条映射均需同时满足：同一项目、同一快照结构、
以及可解释的 CRF 数据结构。未列出的相似名称仍交给对象解析器报歧义，不能
凭名称自动选择字段。
"""
from __future__ import annotations

from dataclasses import dataclass


CHUNFENG_PROJECT_ID = 1718


@dataclass(frozen=True)
class SemanticFieldMapping:
    field_label: str
    form_name: str
    condition_field: str = ''
    condition_value: str = ''
    reason: str = ''


def map_field_reference(
    *, project_id: int | None, form_name: str, field_label: str,
    comparison_operator: str = '',
) -> SemanticFieldMapping:
    """返回可安全重写的字段引用。

    春风化雨的生命体征是重复表：``检查项目(VSTEST)`` 标识项目，
    ``检查结果(VSORRES)`` 承载数值。DVP 的“体温”等是业务项目名，并非
    独立 CRF 字段。仅在单字段/数值规则中把它改写为同一重复行的结果字段，
    并附加项目条件；两项目间比较需要跨重复行关联，故刻意不在此自动化。
    """
    form = (form_name or '').strip()
    field = (field_label or '').strip()
    if int(project_id or 0) != CHUNFENG_PROJECT_ID:
        return SemanticFieldMapping(field, form)

    # 已由项目 CRF 结构核实的命名差异：DVP “妊娠试验”对应 CRF “妊娠检查”。
    if form == '妊娠试验':
        return SemanticFieldMapping(
            '检查方式' if field == '检查类型' else field,
            '妊娠检查',
            reason='春风化雨 CRF 已验证：妊娠试验/检查类型对应妊娠检查/检查方式',
        )

    vital_items = {'体温', '脉搏', '呼吸频率', '呼吸', '收缩压', '舒张压'}
    cross_item_operators = {
        'FIELD_EQUAL', 'FIELD_NOT_EQUAL', 'FIELD_GREATER_THAN', 'FIELD_LESS_THAN',
        'FIELD_GREATER_THAN_OR_EQUAL', 'FIELD_LESS_THAN_OR_EQUAL',
    }
    if form == '生命体征' and field in vital_items and comparison_operator not in cross_item_operators:
        return SemanticFieldMapping(
            '检查结果', '生命体征',
            condition_field='检查项目', condition_value=field,
            reason=f'春风化雨生命体征重复表：检查项目={field} 时的检查结果',
        )
    return SemanticFieldMapping(field, form)
