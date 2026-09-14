"""将 DVP 中“同一规则适用于多个访视”的安全写法展开为 RDMP 可绑定规则。"""

from __future__ import annotations

import copy
import re

from services.rule_selector_hints import lookup_rule_selector_hint
from services.visit_scope import is_all_visit_scope, scope_from_selector_path, visit_scope_mode


_EXPANDABLE_TYPES = {'REQUIRED', 'CONDITIONAL_REQUIRED', 'COMPARISON', 'LAB', 'DERIVED_CALCULATE'}
_VISIT_SPLITTER = re.compile(r'[、；;|\n]+')


def _split_visits(value: str) -> list[str]:
    """只按 DVP 的访视枚举分隔符拆分，不按 `/` 分隔（它常在单个访视名中）。"""
    return [part.strip() for part in _VISIT_SPLITTER.split(str(value or '')) if part.strip()]


def _same_scope(value: str, scope: str) -> bool:
    return not value or str(value).strip() == scope.strip()


def _is_safe_to_expand(check: dict, scope: str) -> bool:
    """只展开“当前行同访视内”的规则，显式跨访视引用绝不擅自改变语义。"""
    if check.get('check_type') not in _EXPANDABLE_TYPES:
        return False
    for key in (
        'target_visit', 'comparison_right_visit', 'comparison_left_auxiliary_visit',
        'comparison_right_auxiliary_visit',
    ):
        if not _same_scope(check.get(key, ''), scope):
            return False
    for clause in check.get('condition_clauses') or []:
        if not _same_scope(clause.get('visit', ''), scope):
            return False
    return True


def _visit_oid_suffix(visit: str, position: int) -> str:
    match = re.search(r'\b(V\d+)\b', visit, flags=re.IGNORECASE)
    if match:
        return match.group(1).upper()
    if '提前退出' in visit:
        return 'EXIT'
    if '不良事件' in visit:
        return 'AE'
    return f'VISIT{position}'


def expand_visit_scoped_checks(
    parsed_checks: list[dict],
    *,
    selector_hints: dict[str, dict] | None = None,
) -> list[dict]:
    """为多个访视共用的同表单规则生成独立的 RDMP 规则草案。

    原始 DVP 条目会保留在每个展开项的 ``source_check_id`` 中；规则 OID 增加
    稳定访视后缀，因此不会与原始 DVP 核查 ID 冲突。
    """
    expanded: list[dict] = []
    for check in parsed_checks:
        row = check.get('dvp_row') or {}
        scope = str(check.get('target_visit') or row.get('visit') or '').strip()
        visits = _split_visits(scope)
        # 同项目已发布规则是最高置信度证据：OID、质疑文案均一致且目标路径已是
        # ``*/*`` 或 ``JHNFS/*`` 时，本条 DVP 必须继续保持一个通配规则。若先按
        # Excel 中的换行拆分，会制造不存在的 _VISIT2/_VISIT3 规则。
        source_oid = str(row.get('source_check_id') or row.get('check_id') or '').strip()
        published_hint = lookup_rule_selector_hint(
            selector_hints, source_oid, row.get('query_desc') or '',
        )
        hint_path = str(((published_hint or {}).get('target') or {}).get('path') or '')
        published_scope = scope_from_selector_path(hint_path)
        if published_scope and published_hint:
            preserved = copy.deepcopy(check)
            preserved_row = dict(preserved.get('dvp_row') or {})
            preserved_row['visit_scope'] = published_scope
            preserved_row['selector_template_source'] = 'PUBLISHED_RULE'
            preserved['dvp_row'] = preserved_row
            expanded.append(preserved)
            continue
        # 北京芯智达 VS-1 等真实规则的 DVP 会在一个单元格中列出完整访视集合。
        # RDMP 的线上成品是一个 ``*/*/form/group/item`` selector，而不是把每个
        # 访视展开成一条规则。保留原条目，后续 object_resolver 负责验证表单结构
        # 确实可安全收敛成该通配路径。
        if is_all_visit_scope(scope):
            preserved = copy.deepcopy(check)
            preserved_row = dict(preserved.get('dvp_row') or {})
            preserved_row['visit_scope'] = visit_scope_mode(scope)
            preserved['dvp_row'] = preserved_row
            expanded.append(preserved)
            continue
        if len(visits) < 2 or not _is_safe_to_expand(check, scope):
            expanded.append(check)
            continue

        for position, visit in enumerate(visits, start=1):
            item = copy.deepcopy(check)
            next_row = dict(item.get('dvp_row') or {})
            original_id = str(next_row.get('check_id') or '').strip()
            if original_id:
                next_row['source_check_id'] = original_id
                next_row['check_id'] = f'{original_id}_{_visit_oid_suffix(visit, position)}'
            next_row['visit'] = visit
            next_row['expanded_visit'] = visit
            item['dvp_row'] = next_row

            # 所有未显式指定访视的操作数都随当前展开访视绑定；仅在前置安全检查
            # 确认它们原本指向当前行范围时才进行赋值。
            for key in (
                'target_visit', 'comparison_right_visit', 'comparison_left_auxiliary_visit',
                'comparison_right_auxiliary_visit',
            ):
                if _same_scope(item.get(key, ''), scope):
                    item[key] = visit
            for clause in item.get('condition_clauses') or []:
                if _same_scope(clause.get('visit', ''), scope):
                    clause['visit'] = visit
            expanded.append(item)
    return expanded
