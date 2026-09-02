"""基于 MongoDB 当前 RDMP 规则缓存生成规则画像。"""

from collections import Counter
from threading import Lock
from time import monotonic

from models.rdmp_rule_cache import RdmpRuleCache, RdmpRuleCacheState
from services.rule_profile import (
    CATEGORY_LABELS, SCENE_LABELS, analyze_rule, classify_rule, normalize_template,
)
from services.rdmp_rule_detail_parser import parse_rule_detail
from services.rule_ast_compiler import (
    activation_unsupported_reason, derivation_unsupported_reason, is_rebindable_activation,
    is_rebindable_derivation, is_rebindable_logic_check, unbound_reference_inputs,
)


_TIME_DATE_FUNCTIONS = {'TIME_DIFF', 'DATE_APART', 'TIME_DIFF_WITHIN_A_DAY', 'NOT_TIME_SERIAL'}
_ROWS_CACHE_TTL_SECONDS = 60
_rows_cache = {'signature': None, 'loaded_at': 0.0, 'rows': None}
_rows_cache_lock = Lock()


def _current_parsed_content(parsed: dict, detail_data: dict) -> dict:
    """兼容已缓存的 AST v1，不要求用户重新从 RDMP 拉取详情。

    v1 没有多激活目标和衍生计算摘要。原始详情已在 Mongo 中持久化，因此只在
    画像读取时于内存中重新解析；下次规则刷新仍会由同步流程持久化为 v2。
    """
    ast = (parsed or {}).get('ast') or {}
    if ast.get('version') == 'rdmp-rule-ast/v2' or not detail_data:
        return parsed or {}
    try:
        upgraded = parse_rule_detail(detail_data)
    except Exception:
        # 画像不可因个别历史详情异常而整体不可用，保留已有摘要。
        return parsed or {}
    return upgraded if (upgraded.get('ast') or {}).get('version') == 'rdmp-rule-ast/v2' else (parsed or {})


def _construction_profile(parsed: dict) -> dict:
    """保留规则的可重绑定构建摘要；来源 selector 的 UID 不作为可直接导入内容。"""
    ast = parsed.get('ast') or {}
    assertion = ast.get('assertion') or {}
    condition = ast.get('condition') or {}
    functions = set(assertion.get('functions') or [])
    scene = ast.get('scene')
    if scene in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
        if is_rebindable_activation(ast):
            capability, reason = 'SUPPORTED_ACTIVATION', '可构建：保留激活目标和条件并重新绑定目标项目路径'
        else:
            capability, reason = 'MANUAL', activation_unsupported_reason(ast)
    elif scene == 'DERIVED_CALCULATE':
        if is_rebindable_derivation(ast):
            capability, reason = 'SUPPORTED_DERIVATION', '可构建：保留衍生计算结构并重新绑定目标项目路径'
        else:
            capability, reason = 'MANUAL', derivation_unsupported_reason(ast)
    elif scene != 'LOGIC_CHECK':
        capability, reason = 'MANUAL', '当前仅支持逻辑核查及已验证的激活场景的安全逆向构建'
    elif functions == {'IS_NA'}:
        raw_inputs = unbound_reference_inputs(condition.get('expression'))
        if raw_inputs:
            capability, reason = 'MANUAL', f'必填条件含无法重绑定的原文变量: {"、".join(raw_inputs[:3])}'
        else:
            capability, reason = 'SUPPORTED_REQUIRED', '可构建：必填/条件必填（需重新绑定目标项目路径）'
    elif functions == {'NOT_NA'}:
        capability, reason = 'SUPPORTED_NOT_EMPTY', '可构建：非空核查（需重新绑定目标项目路径）'
    elif functions & _TIME_DATE_FUNCTIONS:
        capability, reason = 'SUPPORTED_TIME_DATE', '可构建：时间/日期比较（需重新绑定目标项目路径）'
    elif is_rebindable_logic_check(ast):
        capability, reason = 'SUPPORTED_REBIND', '可构建：保留真实规则表达式并重新绑定目标项目路径'
    else:
        capability, reason = 'MANUAL', '暂不支持的结果表达式，保留 AST 供人工完善'
    target = ast.get('target') or {}
    guards = ast.get('guards') or []
    return {
        'ast_version': ast.get('version'),
        'writing_pattern': ast.get('writing_pattern') or parsed.get('writing_pattern') or '',
        'build_capability': capability,
        'build_reason': reason,
        'target': target,
        'guard_fields': [((guard.get('operand') or {}).get('field') or {}).get('name') for guard in guards if guard.get('type') == 'NOT_EMPTY'],
        'condition_functions': condition.get('functions') or [],
        'condition_expression': condition.get('expression_string') or parsed.get('condition_expression') or '',
        'assertion_functions': assertion.get('functions') or [],
        'assertion_expression': assertion.get('expression_string') or parsed.get('result_expression') or '',
        'tags': ast.get('tags') or {},
    }


def _rows():
    # 仅使用详情完整拉取成功的快照，避免失败批次造成画像统计缺失。
    # 原始详情 detail_data 可能很大；画像只需解析后的轻量字段，避免每次统计重复读取完整 JSON。
    states = list(RdmpRuleCacheState.objects(active_batch_id__ne=None, failed_count=0).only(
        'local_project_id', 'active_batch_id', 'rdmp_project_id', 'project_name', 'project_code',
        'version_id', 'refreshed_at', 'failed_count',
    ))
    active = {(state.local_project_id, state.active_batch_id): state for state in states if state.active_batch_id}
    signature = tuple(sorted(
        (str(state.local_project_id), str(state.active_batch_id), str(state.refreshed_at))
        for state in active.values()
    ))
    now = monotonic()
    with _rows_cache_lock:
        if _rows_cache['signature'] == signature and now - _rows_cache['loaded_at'] < _ROWS_CACHE_TTL_SECONDS:
            return _rows_cache['rows'], states

    rows = []
    for (local_project_id, batch_id), state in active.items():
        for rule in RdmpRuleCache.objects(local_project_id=local_project_id, sync_batch_id=batch_id).only(
            'rule_id', 'rule_oid', 'rule_name', 'query_description', 'parsed_content',
            'detail_data', 'rdmp_project_id', 'snapshot_id',
        ):
            parsed = _current_parsed_content(rule.parsed_content or {}, rule.detail_data or {})
            try:
                scene = int(parsed.get('scene') if parsed.get('scene') not in (None, '') else 0)
            except (TypeError, ValueError):
                scene = 0
            try:
                project_id = int(rule.rdmp_project_id)
            except (TypeError, ValueError):
                project_id = 0
            text = rule.query_description or rule.rule_name or parsed.get('query_text') or ''
            category = classify_rule(text, scene)
            rows.append({
                'id': rule.rule_id, 'oid': rule.rule_oid, 'name': text or rule.rule_name,
                'scene': scene, 'scene_label': SCENE_LABELS.get(scene, '其他场景'),
                'status': parsed.get('status', ''), 'project_id': project_id,
                'project_name': state.project_name or '', 'project_code': state.project_code or '', 'version_id': state.version_id,
                'snapshot_id': rule.snapshot_id, 'trace_key': '', 'is_oid_up': 0,
                'created_time': '', 'updated_time': '', 'category': category,
                'category_label': CATEGORY_LABELS[category], 'template': normalize_template(text),
                'construction': _construction_profile(parsed),
                **analyze_rule(text, scene),
            })
    with _rows_cache_lock:
        _rows_cache.update(signature=signature, loaded_at=now, rows=rows)
    return rows, states


def _counts(rows, key, label_key):
    result = Counter(row[key] for row in rows)
    labels = {row[key]: row[label_key] for row in rows}
    return [{key: value, 'label': labels.get(value, value), 'count': count} for value, count in result.most_common()]


def load_cached_rule_profile_summary():
    rows, states = _rows()
    if not states:
        return None
    total = len(rows)
    missing = [row for row in rows if row['missing_type'] != 'NOT_MISSING']
    projects = Counter(row['project_id'] for row in rows)
    refreshed = max((state.refreshed_at for state in states if state.refreshed_at), default=None)
    percent = lambda values, denominator: [{**row, 'percent': round(row['count'] * 100 / (denominator or 1), 2)} for row in values]
    return {
        'data_source': 'rdmp_cache', 'source_label': 'RDMP 接口缓存（MongoDB）',
        'selection_note': '统计已刷新项目的当前 RDMP 规则快照；刷新项目规则后画像自动更新。',
        'source_rows': total, 'selected_rows': total, 'project_count': len(projects),
        'project_name_count': 0, 'missing_rule_count': len(missing),
        'last_refreshed_at': refreshed.isoformat() + 'Z' if refreshed else None,
        'scene_counts': percent(_counts(rows, 'scene', 'scene_label'), total),
        'category_counts': percent(_counts(rows, 'category', 'category_label'), total),
        'signal_counts': percent(_counts(rows, 'signal_type', 'signal_label'), total),
        'missing_type_counts': percent(_counts(missing, 'missing_type', 'missing_type_label'), len(missing)),
        'scope_counts': percent(_counts(rows, 'scope_type', 'scope_label'), total),
        'complexity_counts': percent(_counts(rows, 'complexity_level', 'complexity_label'), total),
        'project_counts': percent([
            {'project_id': key, 'count': count,
             'project_name': next((row['project_name'] for row in rows if row['project_id'] == key and row['project_name']), ''),
             'project_code': next((row['project_code'] for row in rows if row['project_id'] == key and row['project_code']), ''),
             'name_status': 'synced' if any(row['project_id'] == key and row['project_name'] for row in rows) else 'missing'}
            for key, count in projects.most_common()
        ], total),
        'status_counts': [],
    }


def load_cached_project_rule_profile(project_id: int):
    """返回单个 RDMP 项目的规则画像，只使用该项目当前完整缓存快照。"""
    rows, states = _rows()
    project_rows = [row for row in rows if row['project_id'] == int(project_id)]
    project_states = []
    for state in states:
        try:
            if int(state.rdmp_project_id) == int(project_id):
                project_states.append(state)
        except (TypeError, ValueError):
            continue
    if not project_rows:
        return {
            'available': False, 'project_id': int(project_id),
            'source_label': 'RDMP 接口缓存（MongoDB）',
            'message': '该项目尚未完成规则详情拉取，暂无可用画像。请先在“规则构建”中刷新“规则详情”。',
        }

    total = len(project_rows)
    missing = [row for row in project_rows if row['missing_type'] != 'NOT_MISSING']
    complex_rows = [row for row in project_rows if row['complexity_level'] in ('COMPLEX', 'VERY_COMPLEX')]
    buildable_rows = [row for row in project_rows if row['construction']['build_capability'].startswith('SUPPORTED_')]
    refreshed = max((state.refreshed_at for state in project_states if state.refreshed_at), default=None)
    percent = lambda values, denominator: [{**row, 'percent': round(row['count'] * 100 / (denominator or 1), 2)} for row in values]
    return {
        'available': True, 'project_id': int(project_id), 'source_label': 'RDMP 接口缓存（MongoDB）',
        'total_rules': total, 'missing_rule_count': len(missing),
        'complex_rule_count': len(complex_rows), 'buildable_rule_count': len(buildable_rows),
        'last_refreshed_at': refreshed.isoformat() + 'Z' if refreshed else None,
        'scene_counts': percent(_counts(project_rows, 'scene', 'scene_label'), total),
        'category_counts': percent(_counts(project_rows, 'category', 'category_label'), total),
        'signal_counts': percent(_counts(project_rows, 'signal_type', 'signal_label'), total),
        'complexity_counts': percent(_counts(project_rows, 'complexity_level', 'complexity_label'), total),
        'missing_type_counts': percent(_counts(missing, 'missing_type', 'missing_type_label'), len(missing)),
    }


def list_cached_rule_profile_rules(**filters):
    rows, states = _rows()
    if not states:
        return None
    keyword = filters.get('keyword', '').lower()
    for key in ('category', 'signal_type', 'missing_type', 'complexity_level'):
        value = filters.get(key)
        if value:
            rows = [row for row in rows if row[key] == value]
    if filters.get('scene') is not None:
        rows = [row for row in rows if row['scene'] == filters['scene']]
    if filters.get('project_id') is not None:
        rows = [row for row in rows if row['project_id'] == filters['project_id']]
    if keyword:
        rows = [row for row in rows if keyword in f"{row['oid']} {row['name']} {row['template']}".lower()]
    rows.sort(key=lambda row: (row['project_id'], str(row['id'])))
    page, size = max(1, filters.get('page', 1)), max(1, min(filters.get('size', 20), 200))
    return {'items': rows[(page - 1) * size:page * size], 'total': len(rows), 'page': page, 'size': size}


def get_cached_rule_profile_detail(project_id: int, rule_id: str):
    """读取画像规则的构建 AST 与原始 RDMP JSON，仅限当前完整同步快照。"""
    for state in RdmpRuleCacheState.objects(active_batch_id__ne=None, failed_count=0):
        try:
            matches_project = int(state.rdmp_project_id) == int(project_id)
        except (TypeError, ValueError):
            matches_project = False
        if not matches_project:
            continue
        row = RdmpRuleCache.objects(
            local_project_id=state.local_project_id,
            sync_batch_id=state.active_batch_id,
            rule_id=str(rule_id),
        ).first()
        if not row:
            continue
        parsed = _current_parsed_content(row.parsed_content or {}, row.detail_data or {})
        return {
            'rule_id': row.rule_id,
            'oid': row.rule_oid,
            'name': row.rule_name,
            'parsed_content': parsed,
            'ast': parsed.get('ast') or {},
            'raw_detail': row.detail_data or {},
        }
    return None
