"""统计一个或多个 DVP 中非空/缺失核查的本地构建成功率。"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from services.dvp_parser import parse_dvp_excel
from services.rule_generator import generate_single_rule
from services.visit_scope_expander import expand_visit_scoped_checks


REQUIRED_TYPES = {'REQUIRED', 'CONDITIONAL_REQUIRED'}


def _paths(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        path = Path(raw).expanduser().resolve()
        if path.is_dir():
            files.extend(sorted((*path.glob('*.xlsx'), *path.glob('*.xls'))))
        elif path.is_file() and path.suffix.lower() in ('.xlsx', '.xls'):
            files.append(path)
    return list(dict.fromkeys(files))


def audit_file(path: Path) -> dict:
    parsed = parse_dvp_excel(str(path))
    expanded = expand_visit_scoped_checks(parsed['parsed_checks'])
    required = [check for check in expanded if check.get('check_type') in REQUIRED_TYPES]
    success = 0
    pending = 0
    failures = Counter()
    examples: dict[str, str] = {}
    by_type = Counter()
    success_by_type = Counter()

    for index, check in enumerate(required, start=1):
        check_type = check.get('check_type') or 'UNKNOWN'
        by_type[check_type] += 1
        if check.get('needs_manual'):
            pending += 1
            reason = str(check.get('manual_reason') or '解析阶段标记为需人工完善')
            failures[reason] += 1
            examples.setdefault(reason, str((check.get('dvp_row') or {}).get('query_desc') or ''))
            continue
        try:
            draft = generate_single_rule(check, fallback_oid=f'AUDIT_{index:04d}')
            if draft.get('needs_manual'):
                pending += 1
                reason = str(draft.get('manual_reason') or '构建阶段标记为需人工完善')
                failures[reason] += 1
                examples.setdefault(reason, str(draft.get('query_desc') or ''))
                continue
            if 'isNA(' not in str(draft.get('result_expression') or ''):
                raise ValueError('结果表达式未生成 isNA 目标核查')
            if check_type == 'CONDITIONAL_REQUIRED' and not draft.get('condition_expression'):
                raise ValueError('条件必填规则缺少条件表达式')
            success += 1
            success_by_type[check_type] += 1
        except Exception as exc:
            reason = str(exc)
            failures[reason] += 1
            examples.setdefault(reason, str((check.get('dvp_row') or {}).get('query_desc') or ''))

    return {
        'file': path.name,
        'source_rows': parsed['total_rows'],
        'required_total': len(required),
        'required_by_type': dict(by_type),
        'build_success': success,
        'build_success_by_type': dict(success_by_type),
        'pending_manual': pending,
        'build_failed': len(required) - success - pending,
        'success_rate': round(success * 100 / len(required), 2) if required else 0,
        'failure_groups': [
            {'reason': reason, 'count': count, 'example': examples[reason]}
            for reason, count in failures.most_common()
        ],
    }


def audit(inputs: list[str]) -> dict:
    files = _paths(inputs)
    if not files:
        raise FileNotFoundError('未找到可读取的 DVP Excel 文件')
    details = [audit_file(path) for path in files]
    total = sum(item['required_total'] for item in details)
    success = sum(item['build_success'] for item in details)
    pending = sum(item['pending_manual'] for item in details)
    failed = sum(item['build_failed'] for item in details)
    return {
        'file_count': len(details),
        'required_total': total,
        'build_success': success,
        'pending_manual': pending,
        'build_failed': failed,
        'success_rate': round(success * 100 / total, 2) if total else 0,
        'files': details,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('paths', nargs='+')
    args = parser.parse_args()
    print(json.dumps(audit(args.paths), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
