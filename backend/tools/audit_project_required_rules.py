"""审计一个本地项目 DVP 的非空/缺失核查构建与 RDMP 语法通过率。

默认只执行本地解析；传入 ``--rdmp`` 时调用 RDMP 的 grammarCheck，只读且不会
创建规则。对象绑定会复用与当前版本、快照一致的已发布规则 OID/路径提示。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from models.account_config_store import get_effective_rdmp_token
from services.dvp_parser import parse_dvp_excel
from services.form_resolver import resolve_batch
from services.pipeline_filter import split_next_step_checks
from services.project_store import dvp_dir, get_project, load_manifest, resolve_project_path
from services.rdmp_rule_pusher import push_dvp_to_rdmp
from services.rule_generator import generate_rules
from services.rule_selector_hints import load_rule_selector_hints
from services.visit_scope_expander import expand_visit_scoped_checks


REQUIRED_TYPES = {'REQUIRED', 'CONDITIONAL_REQUIRED'}


def _pick_dvp(project: dict, filename: str) -> Path:
    directory = dvp_dir(project)
    if filename:
        path = directory / filename
        if not path.is_file():
            raise FileNotFoundError(f'DVP 文件不存在: {path}')
        return path
    candidates = sorted(
        (*directory.glob('*.xlsx'), *directory.glob('*.xls')),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(f'项目 DVP 目录中没有 Excel: {directory}')
    return candidates[0]


def _failure_groups(results: list[dict]) -> list[dict]:
    counts = Counter()
    examples: dict[str, str] = {}
    for item in results:
        if item.get('status') != 'failed':
            continue
        message = str(item.get('message') or '未知失败')
        if '同等匹配对象' in message:
            category = '字段存在多个同等匹配对象'
        elif '未找到字段' in message:
            category = '未找到字段'
        elif '未找到表单' in message:
            category = '未找到表单'
        elif '语法' in message or 'grammar' in message.lower():
            category = 'RDMP 语法校验失败'
        else:
            category = message.split('；', 1)[0][:100]
        counts[category] += 1
        examples.setdefault(category, message)
    return [
        {'category': category, 'count': count, 'example': examples[category]}
        for category, count in counts.most_common()
    ]


def _type_summary(results: list[dict]) -> dict[str, dict]:
    summary: dict[str, Counter] = {}
    for item in results:
        check_type = str(item.get('check_type') or 'UNKNOWN')
        counts = summary.setdefault(check_type, Counter())
        counts[item.get('status') or 'unknown'] += 1
    return {key: dict(value) for key, value in summary.items()}


def _failure_samples(results: list[dict], limit: int = 30) -> list[dict]:
    return [
        {
            'rule_oid': item.get('rule_oid'),
            'check_type': item.get('check_type'),
            'rule_name': item.get('rule_name'),
            'message': item.get('message'),
        }
        for item in results if item.get('status') == 'failed'
    ][:limit]


def audit(
    local_project_id: str,
    filename: str = '',
    *,
    run_rdmp: bool = False,
    rule_oids: list[str] | None = None,
) -> dict:
    project = get_project(local_project_id)
    if not project:
        raise ValueError(f'本地项目不存在: {local_project_id}')
    project_path = resolve_project_path(project)
    manifest = load_manifest(project_path)
    rdmp = manifest.get('rdmp') or {}
    required_context = ('project_id', 'version_id', 'snapshot_id')
    if any(not rdmp.get(key) for key in required_context):
        raise ValueError('项目 RDMP 上下文不完整')

    hints = load_rule_selector_hints(
        project_path,
        project_id=int(rdmp['project_id']),
        version_id=int(rdmp['version_id']),
        snapshot_id=int(rdmp['snapshot_id']),
    )
    parsed = parse_dvp_excel(str(_pick_dvp(project, filename)))
    expanded = expand_visit_scoped_checks(parsed['parsed_checks'], selector_hints=hints)
    resolved = resolve_batch(expanded, project)['expanded_checks']
    required = [check for check in resolved if check.get('check_type') in REQUIRED_TYPES]
    executable, pending_manual = split_next_step_checks(required)
    rules = generate_rules(executable)
    selected_oids = {str(value).strip() for value in (rule_oids or []) if str(value).strip()}
    if selected_oids:
        selected = [
            (check, rule) for check, rule in zip(executable, rules)
            if str(rule.get('rule_oid') or '') in selected_oids
        ]
        executable = [item[0] for item in selected]
        rules = [item[1] for item in selected]

    report = {
        'project': project.get('name') or local_project_id,
        'source_rows': parsed['total_rows'],
        'expanded_rows': len(expanded),
        'required_total': len(required),
        'required_by_type': dict(Counter(check['check_type'] for check in required)),
        'executable': len(executable),
        'selected_rule_oids': sorted(selected_oids),
        'pending_manual': len(pending_manual),
        'published_hint_count': len(hints),
        'published_scope_preserved': sum(
            1 for check in expanded
            if (check.get('dvp_row') or {}).get('selector_template_source') == 'PUBLISHED_RULE'
        ),
        'wildcard_scope_total': sum(
            1 for check in expanded if (check.get('dvp_row') or {}).get('visit_scope')
        ),
    }
    if not run_rdmp:
        return report

    token = (get_effective_rdmp_token() or rdmp.get('token') or '').strip()
    if not token:
        raise ValueError('缺少当前 RDMP 登录 Token')

    def progress(done: int, total: int, result) -> None:
        if done == 1 or done == total or done % 25 == 0:
            print(f'RDMP grammarCheck: {done}/{total}', flush=True)

    outcome = push_dvp_to_rdmp(
        executable,
        rules,
        base_url=rdmp.get('base_url') or '',
        token=token,
        project_id=int(rdmp['project_id']),
        version_id=int(rdmp['version_id']),
        snapshot_id=int(rdmp['snapshot_id']),
        dry_run=True,
        on_progress=progress,
        selector_hints=hints,
    )
    summary = outcome['summary']
    checked = summary['dry_run_ok'] + summary['failed']
    report['rdmp'] = {
        **summary,
        'success_rate': round(summary['dry_run_ok'] * 100 / checked, 2) if checked else 0,
        'by_type': _type_summary(outcome['results']),
        'failure_groups': _failure_groups(outcome['results']),
        'failure_samples': _failure_samples(outcome['results']),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('local_project_id')
    parser.add_argument('--filename', default='')
    parser.add_argument('--rdmp', action='store_true', help='调用只读 RDMP grammarCheck')
    parser.add_argument('--rule-oid', action='append', default=[], help='只校验指定规则 OID，可重复传入')
    args = parser.parse_args()
    print(json.dumps(
        audit(
            args.local_project_id, args.filename,
            run_rdmp=args.rdmp, rule_oids=args.rule_oid,
        ),
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == '__main__':
    main()
