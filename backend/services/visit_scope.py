"""DVP 访视范围的保守判定。

RDMP 的 ``*`` 并不是字段名通配，也不是把多个同名字段拼成一个对象；它代表
同一套表单结构在“所有访视”中的一个 selector。只有 DVP 明确覆盖较完整的
访视集合时才允许使用，少量枚举访视仍由 visit_scope_expander 拆成独立规则。
"""

from __future__ import annotations

import html
import re


ALL_EVENT_GROUPS = 'ALL_EVENT_GROUPS'
PLANNED_VISITS = 'PLANNED_VISITS'
NO_WILDCARD = 'NO_WILDCARD'

_ALL_VISIT_WORDS = ('所有访视', '全部访视', '各访视', '全访视', '所有时间点')
_NON_PLANNED_WORDS = ('脱落', '计划外', '非计划', '提前退出', '不良事件', 'AE访视')
_VISIT_CODE = re.compile(r'(?<![A-Za-z0-9])[Vv]\s*(\d+)(?![A-Za-z0-9])')


def visit_scope_mode(value: str) -> str:
    """判断 DVP 的访视范围能否映射到 RDMP 的哪一种通配 selector。

    真实 DVP 常把 V1～V7 和脱落/计划外访视写在一个合并单元格中，并不一定使用
    统一的分隔符。这里要求至少四个不同 ``V`` 编号，避免把“V1、V2”这类有限
    访视误扩大为所有访视。包含脱落/计划外等非计划范围时才使用 ``*/*``；仅有
    连续计划访视时使用 ``JHNFS/*``，不误覆盖非计划访视。
    """
    text = html.unescape(str(value or '')).replace('&#10;', '\n')
    compact = re.sub(r'\s+', '', text)
    if not compact:
        return NO_WILDCARD
    if any(word in compact for word in _ALL_VISIT_WORDS):
        return ALL_EVENT_GROUPS
    visit_codes = {match.group(1) for match in _VISIT_CODE.finditer(text)}
    if len(visit_codes) < 4:
        return NO_WILDCARD
    if any(word.lower() in compact.lower() for word in _NON_PLANNED_WORDS):
        return ALL_EVENT_GROUPS
    return PLANNED_VISITS


def is_all_visit_scope(value: str) -> bool:
    """兼容调用方：是否可安全生成任一全访视通配路径。"""
    return visit_scope_mode(value) != NO_WILDCARD


def scope_from_selector_path(path: str) -> str:
    """从已发布 selector 路径还原明确的访视通配范围。"""
    value = str(path or '')
    if value.startswith('*/*/'):
        return ALL_EVENT_GROUPS
    if re.match(r'^[^*/]+/\*/', value):
        return PLANNED_VISITS
    return ''
