"""通用表单解析服务。

从 RDMP 项目缓存清单中解析表单 OID 映射，支持：
1. 名称精确匹配
2. 复合表单名括号拆分匹配
3. LAB 结构自动发现（基于 SYSLBORRES/LBCLSIG/ZCZFW 字段三元组）
4. 子串包含匹配（兜底）

不依赖中文名称——LAB 发现基于 CDISC 标准 OID，跨项目通用。
"""

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ── 实验室标准字段 OID（CDISC 标准，跨项目通用） ──
LAB_FIELD_OIDS = frozenset({'SYSLBORRES', 'LBCLSIG', 'ZCZFW'})


# ── 数据结构 ──

@dataclass
class FormMatch:
    """DVP 表单名到 RDMP 表单的匹配结果。"""
    dvp_form_name: str          # DVP 原始 form_name
    rdmp_form_name: str         # RDMP formName
    rdmp_form_oid: str          # RDMP 表单 OID
    rdmp_form_id: str           # RDMP 表单 id
    match_level: str            # "exact" | "normalized_exact" | "bracket_split" | ...
    is_lab_capable: bool = False


class FormResolutionContext:
    """项目表单索引，用于快速查找。"""

    def __init__(self):
        self.name_index: dict[str, dict] = {}        # formName → form 记录
        self.oid_index: dict[str, dict] = {}          # oid → form 记录
        self.lab_capable_forms: list[dict] = []       # 结构发现的 lab 表单
        self.name_to_oid: dict[str, str] = {}          # formName → oid (用于向后兼容)
        self.forms: list[dict] = []
        self._form_names_lower: dict[str, str] = {}    # lower(name) → 原始 name


# ── 构建索引 ──

def build_resolution_context(project: dict | None) -> FormResolutionContext | None:
    """从项目缓存构建表单解析上下文。如果项目未初始化则返回 None。"""
    if not project:
        return None

    from services.project_store import resolve_project_path

    rp = Path(resolve_project_path(project))
    forms_path = rp / 'rdmp' / 'forms.json'
    items_path = rp / 'rdmp' / 'form_items.json'

    if not forms_path.exists():
        return None

    ctx = FormResolutionContext()

    # ── 加载 forms.json ──
    with open(forms_path, encoding='utf-8') as f:
        raw = json.load(f)
    forms = _as_list(raw)
    ctx.forms = forms

    for fm in forms:
        if not isinstance(fm, dict):
            continue
        fname = _pick(fm, 'formName', 'name')
        foid = _pick(fm, 'oid', 'formOid')
        fid = str(fm.get('id') or '')
        if fname:
            ctx.name_index[fname] = fm
            ctx._form_names_lower[fname.lower()] = fname
            if foid:
                ctx.name_to_oid[fname] = foid
                ctx.oid_index[foid] = fm

    # ── 加载 form_items.json（可选）──
    if items_path.exists():
        with open(items_path, encoding='utf-8') as f:
            raw = json.load(f)
        fields = _as_list(raw)
        ctx.lab_capable_forms = _discover_lab_forms(fields)

    return ctx


def _as_list(raw: Any) -> list:
    """兼容多种 JSON 响应格式，统一返回 list。"""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        data = raw.get('data')
        if isinstance(data, dict):
            return data.get('results') or data.get('list') or data.get('records') or []
        return raw.get('results') or raw.get('list') or raw.get('records') or data or []
    return []


def _pick(row: dict, *keys: str) -> str:
    """取第一个非空字段值。"""
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ''


def _normalized_form_name(value: str) -> str:
    """规范换行、HTML 换行实体、全角标点及多余空格，用于确定性名称匹配。"""
    text = unicodedata.normalize('NFKC', value or '')
    text = re.sub(r'&#(?:10|13);?', ' ', text, flags=re.IGNORECASE)
    text = text.replace('\xa0', ' ').replace('，', ',').replace('；', ';')
    text = re.sub(r'\s+', ' ', text).strip().lower()
    return re.sub(r'\s*([,;()])\s*', r'\1', text)


# ── LAB 结构自动发现 ──

def _discover_lab_forms(fields: list[dict]) -> list[dict]:
    """按 formId 分组字段 OID，找出包含 LAB 三元组的表单。

    基于 CDISC 标准 OID（SYSLBORRES + LBCLSIG + ZCZFW），不依赖中文名称。
    """
    form_fields: dict[str, set[str]] = defaultdict(set)
    form_info: dict[str, dict] = {}

    for f in fields:
        if not isinstance(f, dict):
            continue
        fid = str(f.get('formId') or '')
        oid = (f.get('oid') or '').strip()
        if not fid or not oid:
            continue
        form_fields[fid].add(oid)
        if fid not in form_info:
            form_info[fid] = {
                'form_id': fid,
                'form_name': f.get('formName', ''),
                'form_oid': f.get('applyField', ''),
            }

    return [
        form_info[fid]
        for fid, oids in form_fields.items()
        if LAB_FIELD_OIDS.issubset(oids)
    ]


# ── 括号拆分 ──

def extract_bracket_subnames(name: str) -> list[str]:
    """提取复合表单名括号内的子表单名，按顿号/逗号/分号拆分。

    '实验室检查（血常规、尿常规、血生化）' → ['血常规', '尿常规', '血生化']
    无括号 → 返回空列表
    """
    m = re.search(r'[（(]([^）)]+)[）)]', name)
    if not m:
        return []
    inner = m.group(1)
    parts = re.split(r'[、,，;；]', inner)
    return [p.strip() for p in parts if p.strip()]


# ── 单条匹配 ──

def resolve_form_oid(
    check_type: str,
    form_name: str,
    ctx: FormResolutionContext,
) -> list[FormMatch]:
    """对一条检查记录进行表单匹配，返回所有匹配项（可能展开为多条）。

    匹配策略（四级降级）：
    1. 精确匹配
    2. 括号拆分 → 精确匹配子名称
    3. LAB 结构自动发现（限 check_type == 'LAB'）
    4. 子串包含匹配（非 LAB 类型兜底）
    """
    if not form_name or not form_name.strip():
        return []

    fn = form_name.strip()

    # ── Level 1: 精确匹配 ──
    if fn in ctx.name_index:
        fm = ctx.name_index[fn]
        fid = str(fm.get('id') or '')
        return [FormMatch(
            dvp_form_name=fn,
            rdmp_form_name=_pick(fm, 'formName', 'name'),
            rdmp_form_oid=_pick(fm, 'oid', 'formOid'),
            rdmp_form_id=fid,
            match_level='exact',
            is_lab_capable=_is_lab_capable(fid, ctx),
        )]

    # ── Level 1.5: 换行、HTML 实体和全角标点归一后精确匹配 ──
    normalized = _normalized_form_name(fn)
    normalized_matches = [
        fm for name, fm in ctx.name_index.items()
        if _normalized_form_name(name) == normalized
    ]
    if len(normalized_matches) == 1:
        fm = normalized_matches[0]
        fid = str(fm.get('id') or '')
        return [FormMatch(
            dvp_form_name=fn,
            rdmp_form_name=_pick(fm, 'formName', 'name'),
            rdmp_form_oid=_pick(fm, 'oid', 'formOid'),
            rdmp_form_id=fid,
            match_level='normalized_exact',
            is_lab_capable=_is_lab_capable(fid, ctx),
        )]

    # ── Level 2: 括号拆分 ──
    sub_names = extract_bracket_subnames(fn)
    matched: list[FormMatch] = []
    if sub_names:
        for sn in sub_names:
            if sn in ctx.name_index:
                fm = ctx.name_index[sn]
                fid = str(fm.get('id') or '')
                matched.append(FormMatch(
                    dvp_form_name=fn,
                    rdmp_form_name=_pick(fm, 'formName', 'name'),
                    rdmp_form_oid=_pick(fm, 'oid', 'formOid'),
                    rdmp_form_id=fid,
                    match_level='bracket_split',
                    is_lab_capable=_is_lab_capable(fid, ctx),
                ))
    if matched:
        return matched

    # ── Level 3: LAB 结构自动发现 ──
    if check_type == 'LAB' and ctx.lab_capable_forms:
        return [FormMatch(
            dvp_form_name=fn,
            rdmp_form_name=lf['form_name'],
            rdmp_form_oid=lf['form_oid'],
            rdmp_form_id=lf['form_id'],
            match_level='lab_structural',
            is_lab_capable=True,
        ) for lf in ctx.lab_capable_forms]

    # ── Level 4: 子串包含（非 LAB 兜底）──
    for map_name, fm in ctx.name_index.items():
        if map_name in fn or fn in map_name:
            fid = str(fm.get('id') or '')
            matched.append(FormMatch(
                dvp_form_name=fn,
                rdmp_form_name=_pick(fm, 'formName', 'name'),
                rdmp_form_oid=_pick(fm, 'oid', 'formOid'),
                rdmp_form_id=fid,
                match_level='substring',
                is_lab_capable=_is_lab_capable(fid, ctx),
            ))
    if matched:
        matched.sort(key=lambda x: len(x.rdmp_form_name))
        return matched

    return []


def _is_lab_capable(form_id: str, ctx: FormResolutionContext) -> bool:
    """检查表单是否包含 LAB 字段三元组。"""
    return any(lf['form_id'] == form_id for lf in ctx.lab_capable_forms)


# ── 批量入口 ──

def resolve_batch(parsed_checks: list[dict], project: dict | None) -> dict:
    """批量处理：为每条检查匹配表单 OID，返回展开后的 checks + 摘要。

    Returns:
        {
            'expanded_checks': [...],    # 展开后的 parsed_checks（form_oid 已注入 dvp_row）
            'form_mapping': {            # 供前端展示的摘要
                'lab_structural_count': int,    # 通过结构发现的 LAB 表单数
                'matched_forms': [               # 所有匹配到的表单
                    {'dvp_form_name': ..., 'rdmp_form_name': ..., 'rdmp_form_oid': ...}
                ],
                'all_lab_capable_forms': [...],  # 项目中所有 lab 表单
                'match_details': [...],           # 每条检查的匹配详情
            },
        }
    """
    ctx = build_resolution_context(project)
    if ctx is None or (not ctx.name_index and not ctx.lab_capable_forms):
        missing = _collect_missing_forms(parsed_checks)
        missing_names = list(dict.fromkeys(missing))
        expanded = [
            _mark_form_unresolved(check, (check.get('dvp_row') or {}).get('form_name', ''))
            if (check.get('dvp_row') or {}).get('form_name') and not (check.get('dvp_row') or {}).get('check_id')
            else check
            for check in parsed_checks
        ]
        return {
            'expanded_checks': expanded,
            'form_mapping': _form_mapping([], [], [], missing_names, parsed_checks),
        }

    expanded: list[dict] = []
    match_details: list[dict] = []
    all_matched: list[dict] = []
    missing: list[str] = []

    for check in parsed_checks:
        row = check.get('dvp_row') or {}

        # 有 check_id 的跳过
        if row.get('check_id'):
            expanded.append(check)
            continue

        form_name = (row.get('form_name') or '').strip()
        if not form_name:
            expanded.append(check)
            continue

        check_type = check.get('check_type', '')
        matches = resolve_form_oid(check_type, form_name, ctx)

        if matches:
            detail_entry = {
                'dvp_form_name': form_name,
                'check_type': check_type,
                'matches': [
                    {
                        'rdmp_form_name': m.rdmp_form_name,
                        'rdmp_form_oid': m.rdmp_form_oid,
                        'rdmp_form_id': m.rdmp_form_id,
                        'match_level': m.match_level,
                        'is_lab_capable': m.is_lab_capable,
                    }
                    for m in matches
                ],
            }
            match_details.append(detail_entry)
            for m in matches:
                all_matched.append({
                    'dvp_form_name': m.dvp_form_name,
                    'rdmp_form_name': m.rdmp_form_name,
                    'rdmp_form_oid': m.rdmp_form_oid,
                    'match_level': m.match_level,
                })
                new_row = dict(row)
                new_row['form_oid'] = m.rdmp_form_oid
                expanded.append({**check, 'dvp_row': new_row})
        else:
            missing.append(form_name)
            expanded.append(_mark_form_unresolved(check, form_name))

    missing_names = list(dict.fromkeys(missing))
    form_mapping = _form_mapping(
        all_matched,
        ctx.lab_capable_forms,
        match_details,
        missing_names,
        parsed_checks,
    )

    return {'expanded_checks': expanded, 'form_mapping': form_mapping}


def _mark_form_unresolved(check: dict, form_name: str) -> dict:
    """未匹配表单只拦截关联规则，不中断整份 DVP。"""
    name = (form_name or '').strip() or '未填写表单'
    reason = f'未找到 DVP 表单「{name}」对应的 RDMP 表单 OID，请确认表单名称或项目初始化数据'
    existing = (check.get('manual_reason') or '').strip()
    if existing and reason not in existing:
        reason = f'{existing}；{reason}'
    return {**check, 'needs_manual': True, 'manual_reason': reason}


def _form_mapping(
    all_matched: list[dict],
    lab_capable_forms: list[dict],
    match_details: list[dict],
    missing_names: list[str],
    parsed_checks: list[dict],
) -> dict[str, Any]:
    lab_structural = [m for m in all_matched if m['match_level'] == 'lab_structural']
    unmatched_counts: dict[str, int] = defaultdict(int)
    for check in parsed_checks:
        row = check.get('dvp_row') or {}
        form_name = (row.get('form_name') or '').strip()
        if form_name in missing_names and not row.get('check_id'):
            unmatched_counts[form_name] += 1
    return {
        'lab_structural_count': len(lab_structural),
        'matched_forms': all_matched,
        'all_lab_capable_forms': [
            {'form_name': lf['form_name'], 'form_oid': lf['form_oid'], 'form_id': lf['form_id']}
            for lf in lab_capable_forms
        ],
        'match_details': match_details,
        'unmatched_forms': [
            {'dvp_form_name': name, 'rule_count': unmatched_counts.get(name, 0)}
            for name in missing_names
        ],
        'unmatched_rule_count': sum(unmatched_counts.values()),
    }


def _collect_missing_forms(parsed_checks: list[dict]) -> list[str]:
    """收集所有缺少 form_oid 的 DVP 表单名。"""
    missing = []
    for check in parsed_checks:
        row = check.get('dvp_row') or {}
        if row.get('check_id'):
            continue
        fn = (row.get('form_name') or '').strip()
        if fn:
            missing.append(fn)
    return missing
