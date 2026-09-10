"""对完整 RDMP 规则库做可续跑的逆向构建覆盖审计。

逐条读取 JSON 数组，不加载数 GB 的规则库到内存。审计只判断表达式 token 能否
在不改变语义的前提下重绑定为当前项目 selector；不会调用 RDMP，也不会创建规则。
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

from services.rdmp_rule_detail_parser import parse_rule_detail
from services.rule_ast_compiler import (
    activation_unsupported_reason,
    derivation_unsupported_reason,
    is_rebindable_activation,
    is_rebindable_derivation,
    is_rebindable_logic_check,
    rebindable_logic_check_unsupported_functions,
    unbound_reference_inputs,
)


def _load_checkpoint(path: Path) -> dict:
    if not path.exists():
        return {'offset': 0, 'processed': 0, 'summary': {}, 'unsupported': {}, 'failures': {}}
    return json.loads(path.read_text(encoding='utf-8'))


def _save_checkpoint(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')


def _classify_rule(item: dict, summary: Counter, unsupported: Counter, failures: Counter) -> None:
    try:
        parsed = parse_rule_detail({'content': item.get('content'), 'desc': item.get('desc')})
        ast = parsed.get('ast') or {}
        scene = ast.get('scene') or 'UNKNOWN'
        if scene == 'LOGIC_CHECK':
            if is_rebindable_logic_check(ast):
                summary['logic_rebindable'] += 1
            else:
                summary['logic_manual'] += 1
                unsupported_functions = rebindable_logic_check_unsupported_functions(ast)
                if unsupported_functions:
                    unsupported.update(unsupported_functions)
                else:
                    raw_inputs = unbound_reference_inputs((ast.get('condition') or {}).get('expression'))
                    if raw_inputs:
                        failures[f'逻辑条件含无法重绑定的原文变量: {raw_inputs[0]}'] += 1
                    elif not ast.get('target'):
                        failures['逻辑核查缺少目标 selector'] += 1
                    else:
                        failures['逻辑核查缺少可重绑定的结构信息'] += 1
        elif scene in ('INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION'):
            if is_rebindable_activation(ast):
                summary['activation_rebindable'] += 1
            else:
                summary['activation_manual'] += 1
                failures[activation_unsupported_reason(ast)] += 1
        elif scene == 'DERIVED_CALCULATE':
            if is_rebindable_derivation(ast):
                summary['derivation_rebindable'] += 1
            else:
                summary['derivation_manual'] += 1
                failures[derivation_unsupported_reason(ast)] += 1
        else:
            summary[f'other:{scene}'] += 1
    except Exception as exc:  # 单条异常不应中断全量审计
        summary['parse_error'] += 1
        failures[type(exc).__name__] += 1


def audit(source_path: Path, checkpoint_path: Path, max_rules: int) -> dict:
    state = _load_checkpoint(checkpoint_path)
    summary = Counter(state.get('summary') or {})
    unsupported = Counter(state.get('unsupported') or {})
    failures = Counter(state.get('failures') or {})
    processed = int(state.get('processed') or 0)
    handled_this_run = 0
    decoder = json.JSONDecoder()
    buffer = ''

    with source_path.open('r', encoding='utf-8', newline='') as source:
        source.seek(int(state.get('offset') or 0))
        exhausted = False
        while not exhausted or buffer.strip():
            if not exhausted:
                chunk = source.read(1024 * 1024)
                if chunk:
                    buffer += chunk
                else:
                    exhausted = True
            while buffer:
                candidate = buffer.lstrip()
                if candidate.startswith('[') or candidate.startswith(','):
                    buffer = candidate[1:]
                    continue
                if candidate.startswith(']'):
                    buffer = ''
                    exhausted = True
                    break
                try:
                    item, used = decoder.raw_decode(candidate)
                except json.JSONDecodeError:
                    buffer = candidate
                    break
                buffer = candidate[used:]
                _classify_rule(item, summary, unsupported, failures)
                processed += 1
                handled_this_run += 1
                if max_rules and handled_this_run >= max_rules:
                    offset = source.tell() - len(buffer.encode('utf-8'))
                    result = {
                        'complete': False,
                        'offset': offset,
                        'processed': processed,
                        'summary': dict(summary),
                        'unsupported': dict(unsupported),
                        'failures': dict(failures),
                    }
                    _save_checkpoint(checkpoint_path, result)
                    return result
            if exhausted and not buffer:
                break

    result = {
        'complete': True,
        'offset': source_path.stat().st_size,
        'processed': processed,
        'summary': dict(summary),
        'unsupported': dict(unsupported),
        'failures': dict(failures),
    }
    _save_checkpoint(checkpoint_path, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--max-rules', type=int, default=0, help='本次最多处理的条数；0 表示直到结束')
    args = parser.parse_args()
    print(json.dumps(audit(args.source, args.checkpoint, args.max_rules), ensure_ascii=False))


if __name__ == '__main__':
    main()
