"""为 DVP AI 补充分类提供经脱敏的规则库结构参考。"""

from __future__ import annotations

from typing import Any

from services.knowledge_base import KNOWLEDGE_BASE


_SAFE_CONSTRUCTION_KEYS = (
    'writing_pattern', 'build_capability', 'condition_functions', 'assertion_functions',
)


def _query_terms(rows: list[Any]) -> list[str]:
    """从当前 DVP 行提取少量检索词，不把整段质疑文本用于缓存查询。"""
    terms: list[str] = []
    for row in rows:
        for value in (getattr(row, 'form_name', ''), getattr(row, 'field_label', '')):
            value = str(value or '').strip()
            if value and value not in terms:
                terms.append(value)
            if len(terms) >= 3:
                return terms
    return terms


def _cached_examples(rows: list[Any], limit: int) -> list[dict]:
    """读取已验证 RDMP 快照的结构摘要；失败时由静态知识库兜底。

    不返回 rule id、OID、UID、selector 或原始表达式，只传递可学习的规则拓扑。
    """
    try:
        from services.rdmp_rule_profile import list_cached_rule_profile_rules
    except Exception:
        return []

    examples: list[dict] = []
    seen: set[tuple] = set()
    for term in _query_terms(rows) or ['']:
        try:
            response = list_cached_rule_profile_rules(keyword=term, page=1, size=limit)
        except Exception:
            # 缓存未同步、Mongo 不可用都不应阻断 DVP 解析。
            return examples
        for row in (response or {}).get('items') or []:
            construction = row.get('construction') or {}
            example = {
                'source': 'rdmp_verified_cache',
                'category': row.get('category_label') or row.get('category') or '',
                'scene': row.get('scene_label') or '',
                'template': row.get('template') or '',
                **{key: construction.get(key) or '' for key in _SAFE_CONSTRUCTION_KEYS},
            }
            signature = tuple(str(example.get(key) or '') for key in ('category', 'scene', 'template', 'writing_pattern'))
            if signature in seen:
                continue
            seen.add(signature)
            examples.append(example)
            if len(examples) >= limit:
                return examples
    return examples


def _static_examples(limit: int) -> list[dict]:
    examples = []
    for item in KNOWLEDGE_BASE.get('check_types') or []:
        examples.append({
            'source': 'builtin_rule_library',
            'category': item.get('label') or item.get('type') or '',
            'scene': '逻辑核查',
            'template': item.get('pattern') or '',
            'writing_pattern': item.get('edc_syntax') or '',
            'build_capability': '仅作分类结构参考，仍需按当前 DVP 字段重新绑定',
            'condition_functions': '',
            'assertion_functions': '',
        })
        if len(examples) >= limit:
            break
    return examples


def retrieve_rule_library_examples(rows: list[Any], *, limit: int = 6) -> list[dict]:
    """返回供模型参考的少量已验证规则结构，保证没有可复用对象路径。"""
    safe_limit = max(1, min(int(limit), 8))
    examples = _cached_examples(rows, safe_limit)
    if len(examples) < safe_limit:
        examples.extend(_static_examples(safe_limit - len(examples)))
    return examples[:safe_limit]
