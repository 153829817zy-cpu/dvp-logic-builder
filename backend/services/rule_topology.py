"""为 DVP 解析结果产出可解释的规则拓扑诊断。

本模块不生成 selector，也不做自动绑定；它只说明一条规则需要的结构、已有证据及
阻断原因，供生成器、前端确认界面和项目复盘共同使用。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any


_ALL_RECORD_WORDS = ('任一', '任何一', '所有', '每条', '每次', '任意')


def _normalize(value: Any) -> str:
    text = unicodedata.normalize('NFKC', str(value or ''))
    return re.sub(r'\s+', '', text).lower()


def _form_profile(check: dict, profile: dict | None) -> dict | None:
    row = check.get('dvp_row') or {}
    form_oid = str(row.get('form_oid') or '').strip()
    form_name = str(check.get('target_form') or row.get('form_name') or '').strip()
    for form in (profile or {}).get('forms') or []:
        if form_oid and str(form.get('oid') or '') == form_oid:
            return form
    normalized = _normalize(form_name)
    matches = [form for form in (profile or {}).get('forms') or [] if _normalize(form.get('name')) == normalized]
    return matches[0] if len(matches) == 1 else None


def _scene(check: dict) -> str:
    source = str((check.get('dvp_row') or {}).get('source_kind') or check.get('scene') or '').upper()
    activation_type = str(check.get('activation_target_type') or '').upper()
    if 'DYNAMIC' in source or activation_type == 'FORM':
        return 'DYNAMIC_ACTIVATION'
    if 'INTABLE' in source or 'IN_FORM' in source or activation_type in {'FIELD', 'GROUP'}:
        return 'INTABLE_ACTIVATION'
    if 'DERIVED' in source or str(check.get('check_type') or '').upper() == 'DERIVED_CALCULATE':
        return 'DERIVED_CALCULATE'
    return 'LOGIC_CHECK'


def _condition_shape(check: dict) -> str:
    clauses = check.get('condition_clauses') or []
    if not clauses and not check.get('condition_field'):
        return 'NONE'
    operators = {str(clause.get('operator') or '').upper() for clause in clauses if isinstance(clause, dict)}
    if len(clauses) > 1:
        return 'AND_OR' if 'OR' in operators else 'AND'
    operator = next(iter(operators), '')
    if 'INCLUDE' in operator:
        return 'INCLUDE'
    if 'NOT_NA' in operator or 'NOTNA' in operator:
        return 'NOT_NA'
    return 'EQUALS'


def diagnose_rule_topology(check: dict, profile: dict | None = None) -> dict:
    """返回单条规则的拓扑、绑定证据及不会生成规则的安全阻断原因。"""
    row = check.get('dvp_row') or {}
    form = _form_profile(check, profile)
    query_text = str(row.get('query_desc') or row.get('rule_desc') or '')
    has_all_records_semantics = any(word in query_text for word in _ALL_RECORD_WORDS)
    repeatability_known = bool(form and (form.get('repeatability_known') or form.get('group_repeatability_known')))
    has_repeatable_node = bool(form and form.get('has_repeatable_node'))

    if has_all_records_semantics and has_repeatable_node:
        target_scope = 'ALL_REPEAT'
    elif has_repeatable_node:
        target_scope = 'CURRENT_REPEAT_CANDIDATE'
    elif repeatability_known:
        target_scope = 'SINGLE'
    else:
        target_scope = 'UNKNOWN'

    target_visit = str(check.get('target_visit') or row.get('visit') or '').strip()
    condition_visits = {
        str(clause.get('visit') or target_visit).strip()
        for clause in check.get('condition_clauses') or [] if isinstance(clause, dict)
    }
    condition_visits.discard('')
    if _scene(check) == 'DYNAMIC_ACTIVATION':
        visit_relation = 'DYNAMIC_VISIT'
    elif condition_visits and condition_visits != {target_visit}:
        visit_relation = 'CROSS_VISIT'
    else:
        visit_relation = 'SAME_VISIT'

    form_oid = str(row.get('form_oid') or '').strip()
    form_oid_source = str(row.get('form_oid_source') or '').strip()
    if form_oid_source == 'PUBLISHED_SELECTOR_HINT':
        binding_evidence = 'PUBLISHED_RULE'
    elif form_oid:
        binding_evidence = 'FORM_OID'
    elif form:
        binding_evidence = 'UNIQUE_FORM_NAME'
    else:
        binding_evidence = 'UNRESOLVED'

    blockers = []
    if not form_oid:
        blockers.append('FORM_OID_MISSING')
    if target_scope == 'UNKNOWN':
        blockers.append('REPEATABILITY_UNKNOWN')
    if _scene(check) == 'DYNAMIC_ACTIVATION':
        if not check.get('condition_field') and not check.get('condition_clauses'):
            blockers.append('DYNAMIC_TRIGGER_SOURCE_MISSING')
        if not check.get('condition_value') and not check.get('condition_clauses'):
            blockers.append('DYNAMIC_TRIGGER_VALUE_MISSING')

    activation_targets = check.get('activation_targets') or []
    return {
        'check_id': row.get('source_check_id') or row.get('check_id') or '',
        'scene': _scene(check),
        'target_count': len(activation_targets) or 1,
        'target_scope': target_scope,
        'visit_relation': visit_relation,
        'condition_shape': _condition_shape(check),
        'binding_evidence': binding_evidence,
        'form': {
            'oid': form_oid or str((form or {}).get('oid') or ''),
            'name': str(check.get('target_form') or row.get('form_name') or ''),
            'has_repeatable_node': has_repeatable_node,
            'scope_type': str((form or {}).get('scope_type') or 'UNKNOWN'),
            'repeatable_group_names': list((form or {}).get('repeatable_group_names') or []),
        },
        'blockers': blockers,
        'automation_ready': not blockers,
    }


def diagnose_rule_topologies(checks: list[dict], profile: dict | None = None) -> list[dict]:
    return [diagnose_rule_topology(check, profile) for check in checks]
