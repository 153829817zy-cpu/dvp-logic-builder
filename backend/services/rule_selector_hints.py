"""从当前项目已发布规则中提取可验证的对象绑定提示。

提示只携带 OID 和结构路径，不直接复用旧 selector 的 UID/contextKey。推送时仍由
RDMP 当前快照重新搜索对象；规则 OID 与质疑文案均一致时才启用，避免用户修改了
DVP 语义后仍套用旧规则路径。
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any


def normalize_rule_text(value: str) -> str:
    text = html.unescape(str(value or '')).replace('＜', '<').replace('＞', '>')
    text = re.sub(r'\s+', '', text).strip()
    # 部分 DVP 将“字段组标题 + 字段标题”合并为一个展示标签，而 RDMP 已发布
    # 文案保留两个连续引用，例如 ``[最大号积木][左手用时]``。同一规则 OID 下
    # 两者指向同一个字段；这里只合并相邻方括号，不改变条件、值或标点。
    while '][' in text:
        text = text.replace('][', '')
    return text


def load_rule_selector_hints(
    project_path: str,
    *,
    project_id: int,
    version_id: int,
    snapshot_id: int,
) -> dict[str, dict]:
    """读取与当前 RDMP 上下文完全一致的规则缓存并按规则 OID 建索引。"""
    rdmp_dir = Path(project_path) / 'rdmp'
    context_path = rdmp_dir / 'context.json'
    rules_path = rdmp_dir / 'rules.json'
    if not context_path.exists() or not rules_path.exists():
        return {}
    try:
        context = json.loads(context_path.read_text(encoding='utf-8'))
        expected = (str(project_id), str(version_id), str(snapshot_id))
        actual = tuple(str(context.get(key) or '') for key in ('project_id', 'version_id', 'snapshot_id'))
        if actual != expected:
            return {}
        rules = json.loads(rules_path.read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return {}

    hints: dict[str, dict] = {}
    for rule in rules if isinstance(rules, list) else []:
        oid = str(rule.get('oid') or rule.get('ruleOid') or '').strip()
        detail = _as_dict(rule.get('detail'))
        if not oid or not detail:
            continue
        target = _selector_hint(detail.get('targetObj'))
        if not target:
            continue
        condition_refs = []
        _collect_selector_hints(detail.get('conditionExp'), condition_refs)
        hints[oid] = {
            'rule_oid': oid,
            'query_text': rule.get('desc') or rule.get('name') or _query_text(detail.get('queryExp')),
            'target': target,
            'conditions': _unique_hints(condition_refs),
        }
    return hints


def hint_matches_draft(hint: dict | None, query_text: str) -> bool:
    if not hint:
        return False
    source = normalize_rule_text(hint.get('query_text'))
    current = normalize_rule_text(query_text)
    return bool(source and current and source == current)


def condition_hint(hint: dict | None, position: int) -> dict | None:
    conditions = (hint or {}).get('conditions') or []
    return conditions[position] if 0 <= position < len(conditions) else None


def _as_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _query_text(value: Any) -> str:
    if not isinstance(value, list):
        return ''
    return ''.join(
        str(item.get('content') or '')
        for item in value if isinstance(item, dict) and item.get('type') == 'INPUT'
    )


def _selector_hint(selector: Any) -> dict:
    if not isinstance(selector, dict) or selector.get('type') != 'SELECTOR':
        return {}
    nodes = [node for node in ((selector.get('selector') or {}).get('list') or []) if isinstance(node, dict)]
    field = next((node for node in reversed(nodes) if node.get('nodeType') == 6), {})
    form = next((node for node in nodes if node.get('nodeType') == 3), {})
    group = next((node for node in reversed(nodes) if node.get('nodeType') == 4), {})
    visit = next((node for node in nodes if node.get('nodeType') == 2), {})
    if not field.get('oid'):
        return {}
    return {
        'field_oid': str(field.get('oid') or ''),
        'form_oid': str(form.get('oid') or ''),
        'group_oid': str(group.get('oid') or ''),
        'visit_oid': str(visit.get('oid') or ''),
        'path': str(selector.get('path') or field.get('fullShortPath') or ''),
    }


def _collect_selector_hints(value: Any, output: list[dict]) -> None:
    if isinstance(value, dict):
        if value.get('type') == 'SELECTOR':
            hint = _selector_hint(value)
            if hint:
                output.append(hint)
            return
        for child in value.values():
            _collect_selector_hints(child, output)
    elif isinstance(value, list):
        for child in value:
            _collect_selector_hints(child, output)


def _unique_hints(items: list[dict]) -> list[dict]:
    result = []
    seen = set()
    for item in items:
        key = (item.get('field_oid'), item.get('form_oid'), item.get('group_oid'), item.get('visit_oid'))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result
