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


class RuleSelectorHints(dict):
    """按规则 OID 主索引、按规范化质疑文本唯一索引的提示集合。

    保持 ``dict`` 兼容性，避免旧调用方的 ``.get(rule_oid)`` 失效；新调用应使用
    :func:`lookup_rule_selector_hint`，以便 DVP 的规则编号缺失或被展开后仍可安全复用
    唯一的线上规则证据。
    """

    def __init__(self, *args, by_query: dict[str, dict] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.by_query = by_query or {}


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
) -> RuleSelectorHints:
    """读取与当前 RDMP 上下文完全一致的规则缓存并按规则 OID 建索引。"""
    rdmp_dir = Path(project_path) / 'rdmp'
    context_path = rdmp_dir / 'context.json'
    rules_path = rdmp_dir / 'rules.json'
    if not context_path.exists() or not rules_path.exists():
        return RuleSelectorHints()
    try:
        context = json.loads(context_path.read_text(encoding='utf-8'))
        expected = (str(project_id), str(version_id), str(snapshot_id))
        actual = tuple(str(context.get(key) or '') for key in ('project_id', 'version_id', 'snapshot_id'))
        if actual != expected:
            return RuleSelectorHints()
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
    # 同一规范化质疑文案只有唯一线上规则时才能作为 OID 缺失时的证据。重复文案
    # 常见于不同表单/访视，绝不能任选其一。
    grouped: dict[str, list[dict]] = {}
    for hint in hints.values():
        key = normalize_rule_text(hint.get('query_text'))
        if key:
            grouped.setdefault(key, []).append(hint)
    by_query = {key: values[0] for key, values in grouped.items() if len(values) == 1}
    return RuleSelectorHints(hints, by_query=by_query)


def lookup_rule_selector_hint(
    hints: dict[str, dict] | None,
    rule_oid: str = '',
    query_text: str = '',
) -> dict | None:
    """返回与 OID 或唯一规范化质疑文案一致的线上 selector 提示。

    当 DVP OID 已存在于线上索引时必须同时命中该 OID 与文案，防止项目内复用/人工
    改写编号误绑；新生成或按访视展开的 OID 不在索引时，才接受唯一文案命中。
    ``load_rule_selector_hints`` 已校验项目、版本和快照一致性。
    """
    if not hints:
        return None
    oid = str(rule_oid or '').strip()
    if oid:
        candidate = hints.get(oid)
        if candidate:
            return candidate if hint_matches_draft(candidate, query_text) else None
    key = normalize_rule_text(query_text)
    by_query = getattr(hints, 'by_query', {})
    candidate = by_query.get(key) if key else None
    if candidate and hint_matches_draft(candidate, query_text):
        return candidate
    return None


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
