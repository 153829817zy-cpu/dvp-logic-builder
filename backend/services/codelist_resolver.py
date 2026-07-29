"""CodeList 条件值：将 DVP 中文标签映射为 RDMP 语法校验所需的编码值。"""
from __future__ import annotations

from typing import Callable, Optional

from services.rdmp_client import RdmpClient


# 常见 DVP 写法 -> 待尝试的 RDMP 编码候选（按优先级）
COMMON_LABEL_CODES: dict[str, list[str]] = {
    '是': ['1', 'Y', 'Yes', 'YES'],
    '否': ['0', 'N', 'No', 'NO'],
    '有': ['1', 'Y'],
    '无': ['0', 'N'],
    '男': ['1', 'M', 'Male'],
    '女': ['2', 'F', 'Female'],
}


class CodelistResolveError(Exception):
    pass


def extract_item_node(field_selector: dict) -> dict:
    selector = field_selector.get('selector') or {}
    nodes = selector.get('list') or []
    return nodes[-1] if nodes else {}


def is_codelist_field(field_selector: dict) -> bool:
    node = extract_item_node(field_selector)
    data_type = (node.get('dataType') or '').strip()
    return data_type == 'CodeList' or node.get('type') == 'selectSummary'


def build_value_candidates(display_value: str, field_selector: Optional[dict] = None) -> list[str]:
    """生成去重后的编码候选列表。"""
    raw = (display_value or '').strip()
    if not raw:
        return []

    normalized = raw.strip('<>「」[]()（）')
    candidates: list[str] = []

    def add(value: str):
        value = (value or '').strip()
        if value and value not in candidates:
            candidates.append(value)

    add(raw)
    if normalized != raw:
        add(normalized)

    for key, codes in COMMON_LABEL_CODES.items():
        if normalized == key or raw == key:
            for code in codes:
                add(code)

    # 已是 ASCII 编码时不再扩展
    if normalized.isascii() and normalized not in COMMON_LABEL_CODES:
        return candidates

    # 兜底：常见单字符编码
    if normalized in ('是', 'Yes', 'yes', 'YES'):
        for code in ('1', 'Y'):
            add(code)
    if normalized in ('否', 'No', 'no', 'NO'):
        for code in ('0', 'N'):
            add(code)

    return candidates


def resolve_codelist_value_with_grammar(
    client: RdmpClient,
    *,
    field_selector: dict,
    display_value: str,
    make_detail_for_value: Callable[[str], dict],
) -> tuple[str, str]:
    """
    为 CodeList 条件字段解析 RDMP 可接受的编码值。
    返回 (编码值, 说明)；非 CodeList 时原样返回 display_value。
    """
    if not is_codelist_field(field_selector):
        return display_value, ''

    candidates = build_value_candidates(display_value, field_selector)
    if not candidates:
        raise CodelistResolveError('条件值为空')

    for code in candidates:
        if _grammar_accepts(client, make_detail_for_value(code)):
            if code != (display_value or '').strip():
                return code, f'条件值「{display_value}」已映射为编码「{code}」'
            return code, ''

    raise CodelistResolveError(
        f'无法将条件值「{display_value}」映射为 RDMP 可接受的 CodeList 编码，'
        f'已尝试：{", ".join(candidates)}'
    )


def _grammar_accepts(client: RdmpClient, detail: dict) -> bool:
    try:
        resp = client.grammar_check(detail)
    except Exception:
        return False
    data = resp.get('data') or {}
    return bool(data.get('validOrNot'))
