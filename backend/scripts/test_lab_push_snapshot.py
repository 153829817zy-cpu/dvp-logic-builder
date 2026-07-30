#!/usr/bin/env python3
"""在指定 RDMP 项目/快照上测试实验室规则（lbIsNormal / notLbIsNormal）能否 grammarCheck 通过。

用法:
  export RDMP_BASE_URL=http://ym-sop-uat3.medinc.cn
  export RDMP_TOKEN=<你的Token>
  python3 backend/scripts/test_lab_push_snapshot.py \\
    --project-id 1570 \\
    --version-id 2003028845971689472 \\
    --snapshot-id 2005520895878119424

可选 --create 在 grammarCheck 通过后真正 createRule（默认仅 dry_run）。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from services.object_resolver import ObjectResolveError, resolve_lab_fields
from services.rdmp_client import RdmpClient, RdmpApiError
from services.rdmp_rule_pusher import PushResult, push_one_rule
from services.rule_generator import generate_single_rule


def _lab_checks() -> list[dict]:
    return [
        {
            'check_type': 'LAB_NORMAL_CHECK',
            'check_type_label': '实验室正常值核查',
            'target_field': '检查结果',
            'condition_field': '临床评估',
            'condition_value': '正常',
            'condition_operator': '!=',
            'lab_function': 'lbIsNormal',
            'lab_result_field': '检查结果',
            'lab_range_field': '正常值范围',
            'needs_manual': False,
            'dvp_row': {
                'seq': 1,
                'form_oid': 'LABTEST',
                'form_name': '实验室检查',
                'visit': '',
                'query_desc': '临床评估为异常时，检查结果应在正常值范围内，请核对。',
            },
        },
        {
            'check_type': 'LAB_NORMAL_CHECK',
            'check_type_label': '实验室正常值核查',
            'target_field': '检查结果',
            'condition_field': '临床评估',
            'condition_value': '正常',
            'condition_operator': '=',
            'lab_function': 'notLbIsNormal',
            'lab_result_field': '检查结果',
            'lab_range_field': '正常值范围',
            'needs_manual': False,
            'dvp_row': {
                'seq': 2,
                'form_oid': 'LABTEST',
                'form_name': '实验室检查',
                'visit': '',
                'query_desc': '临床评估为正常，检查结果超出正常值范围，请核对。',
            },
        },
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description='Test lab rule push to RDMP snapshot')
    parser.add_argument('--base-url', default=os.getenv('RDMP_BASE_URL', 'http://ym-sop-uat3.medinc.cn'))
    parser.add_argument('--token', default=os.getenv('RDMP_TOKEN', ''))
    parser.add_argument('--project-id', type=int, required=True)
    parser.add_argument('--version-id', type=int, required=True)
    parser.add_argument('--snapshot-id', type=int, required=True)
    parser.add_argument('--create', action='store_true', help='Actually create rules after grammarCheck')
    args = parser.parse_args()

    if not args.token:
        print('ERROR: 请设置 RDMP_TOKEN 环境变量或 --token')
        return 1

    client = RdmpClient(args.base_url, args.token)

    try:
        basic = client.get_project_basic(args.project_id)
        print(f"项目 [{args.project_id}] {basic.get('projectName') or basic.get('name')}")
    except RdmpApiError as exc:
        print(f'ERROR: 无法访问项目（Token 可能无效）: {exc}')
        return 1

    print(f'版本 ID: {args.version_id}')
    print(f'快照 ID: {args.snapshot_id}')

    try:
        lab = resolve_lab_fields(
            client,
            snapshot_id=args.snapshot_id,
            version_id=args.version_id,
            result_field_label='检查结果',
            range_field_label='正常值范围',
            condition_field_label='临床评估',
            project_id=args.project_id,
        )
    except ObjectResolveError as exc:
        print(f'ERROR: 字段解析失败: {exc}')
        return 1

    for key, sel in lab.items():
        leaf = sel['selector']['list'][-1]
        print(f"  {key}: {leaf.get('cnName')} ({leaf.get('oid')}) type={leaf.get('type')}")

    all_ok = True
    for check in _lab_checks():
        draft = generate_single_rule(check, form_seq=check['dvp_row']['seq'])
        result = PushResult()
        try:
            push_one_rule(
                client,
                check,
                draft,
                project_id=args.project_id,
                version_id=args.version_id,
                snapshot_id=args.snapshot_id,
                dry_run=not args.create,
                result=result,
            )
        except Exception as exc:
            all_ok = False
            print(f"[{check['lab_function']}] EXCEPTION: {exc}")
            continue

        ok = result.status in ('dry_run_ok', 'success')
        all_ok = all_ok and ok
        print(f"[{check['lab_function']}] status={result.status} grammar={result.grammar_valid}")
        print(f"  logic: {draft.get('logic_expression', '')[:100]}...")
        if result.message:
            print(f"  msg: {result.message}")
        if args.create and result.rule_oid:
            print(f"  oid: {result.rule_oid}")

    return 0 if all_ok else 2


if __name__ == '__main__':
    raise SystemExit(main())
