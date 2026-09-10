"""DVP 非空规则构建与 RDMP 校验统计。"""

from collections import Counter
from typing import Any


REQUIRED_TYPES = ('REQUIRED', 'CONDITIONAL_REQUIRED')
REQUIRED_TYPE_LABELS = {
    'REQUIRED': '普通非空',
    'CONDITIONAL_REQUIRED': '条件非空',
}
_RDMP_PASSED_STATUSES = {'success', 'dry_run_ok'}


def _value(item: Any, key: str, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator * 100 / denominator, 2) if denominator else 0.0


def summarize_required_rules(
    parsed_checks: list[Any],
    rules: list[Any],
    push_results: list[Any] | None = None,
) -> dict:
    """汇总普通非空和条件非空规则。

    本地构建以 DVP 中识别出的全部非空规则为分母；规则生成成功且未标记
    ``needs_manual`` 才计为成功。RDMP 成功率以实际返回通过/失败的规则为
    分母，覆盖率则仍以 DVP 全部非空规则为分母。
    """
    totals = Counter(
        _value(check, 'check_type')
        for check in parsed_checks
        if _value(check, 'check_type') in REQUIRED_TYPES
    )
    local_success = Counter(
        _value(rule, 'check_type')
        for rule in rules
        if _value(rule, 'check_type') in REQUIRED_TYPES
        and not bool(_value(rule, 'needs_manual', False))
    )

    result_counts = {rule_type: Counter() for rule_type in REQUIRED_TYPES}
    for result in push_results or []:
        rule_type = _value(result, 'check_type')
        if rule_type in REQUIRED_TYPES:
            result_counts[rule_type][_value(result, 'status', 'unknown')] += 1

    by_type = []
    for rule_type in REQUIRED_TYPES:
        total = totals[rule_type]
        built = min(local_success[rule_type], total)
        pending = max(total - built, 0)
        counts = result_counts[rule_type]
        passed = sum(counts[status] for status in _RDMP_PASSED_STATUSES)
        failed = counts['failed']
        skipped = counts['skipped']
        tested = passed + failed
        by_type.append({
            'code': rule_type,
            'label': REQUIRED_TYPE_LABELS[rule_type],
            'total': total,
            'local_success': built,
            'local_pending_manual': pending,
            'local_success_rate': _rate(built, total),
            'rdmp_tested': tested,
            'rdmp_passed': passed,
            'rdmp_failed': failed,
            'rdmp_skipped': skipped,
            'rdmp_success_rate': _rate(passed, tested),
            'rdmp_coverage_rate': _rate(passed, total),
        })

    total = sum(item['total'] for item in by_type)
    built = sum(item['local_success'] for item in by_type)
    pending = sum(item['local_pending_manual'] for item in by_type)
    has_rdmp_results = push_results is not None
    rdmp = None
    if has_rdmp_results:
        passed = sum(item['rdmp_passed'] for item in by_type)
        failed = sum(item['rdmp_failed'] for item in by_type)
        skipped = sum(item['rdmp_skipped'] for item in by_type)
        tested = passed + failed
        rdmp = {
            'tested': tested,
            'passed': passed,
            'failed': failed,
            'skipped': skipped,
            'success_rate': _rate(passed, tested),
            'coverage_rate': _rate(passed, total),
        }

    return {
        'total': total,
        'local': {
            'success': built,
            'pending_manual': pending,
            'success_rate': _rate(built, total),
        },
        'rdmp': rdmp,
        'by_type': by_type,
    }
