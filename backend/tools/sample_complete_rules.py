"""从大体积完整规则 JSON 中按项目抽取稳定比例的原始规则记录。"""

import argparse
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from json import JSONDecodeError, JSONDecoder
from pathlib import Path


def iter_json_array(path: Path, chunk_size: int = 1024 * 1024):
    """流式读取顶层 JSON 数组，避免将 GB 级源文件载入内存。"""
    decoder = JSONDecoder()
    buffer = ''
    array_started = False
    with path.open(encoding='utf-8') as handle:
        while True:
            chunk = handle.read(chunk_size)
            if chunk:
                buffer += chunk
            position = 0
            while True:
                while position < len(buffer) and buffer[position].isspace():
                    position += 1
                if not array_started:
                    if position >= len(buffer):
                        break
                    if buffer[position] != '[':
                        raise ValueError('源文件顶层必须为 JSON 数组')
                    array_started = True
                    position += 1
                    continue
                while position < len(buffer) and buffer[position].isspace():
                    position += 1
                if position >= len(buffer):
                    break
                if buffer[position] == ']':
                    return
                if buffer[position] == ',':
                    position += 1
                    continue
                try:
                    item, next_position = decoder.raw_decode(buffer, position)
                except JSONDecodeError:
                    break
                if not isinstance(item, dict):
                    raise ValueError('规则数组中存在非对象记录')
                yield item
                position = next_position
            buffer = buffer[position:]
            if not chunk:
                if buffer.strip():
                    raise ValueError('源文件 JSON 格式不完整')
                return


def project_sort_key(project_id: str) -> tuple[str, str]:
    # 哈希排序使样本不偏向 ID 较小或较早创建的项目，并保证每次结果一致。
    return hashlib.sha256(project_id.encode('utf-8')).hexdigest(), project_id


def write_subset(source: Path, output: Path, ratio: float) -> dict:
    project_ids = set()
    source_rule_count = 0
    for row in iter_json_array(source):
        source_rule_count += 1
        project_id = row.get('project_id')
        if project_id not in (None, ''):
            project_ids.add(str(project_id))

    if not project_ids:
        raise ValueError('源文件中没有有效 project_id')
    selected_project_count = max(1, math.ceil(len(project_ids) * ratio))
    selected_projects = sorted(project_ids, key=project_sort_key)[:selected_project_count]
    selected_set = set(selected_projects)

    temporary = output.with_suffix(output.suffix + '.tmp')
    selected_rule_count = 0
    with temporary.open('w', encoding='utf-8') as handle:
        handle.write('[\n')
        first = True
        for row in iter_json_array(source):
            if str(row.get('project_id')) not in selected_set:
                continue
            if not first:
                handle.write(',\n')
            json.dump(row, handle, ensure_ascii=False, separators=(',', ':'))
            first = False
            selected_rule_count += 1
        handle.write('\n]\n')
    os.replace(temporary, output)

    return {
        'source_file': source.name,
        'source_rule_count': source_rule_count,
        'source_project_count': len(project_ids),
        'sample_ratio': ratio,
        'selected_project_count': selected_project_count,
        'selected_project_ids': selected_projects,
        'selected_rule_count': selected_rule_count,
        'output_file': output.name,
        'generated_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        'selection_method': '按 project_id 的 SHA-256 稳定排序取前 N 个项目；保留每个选中项目的全部原始规则记录。',
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ratio', type=float, default=0.1)
    args = parser.parse_args()
    if not 0 < args.ratio <= 1:
        raise SystemExit('--ratio 必须在 (0, 1] 内')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = write_subset(args.source, args.output, args.ratio)
    manifest = args.output.with_name(args.output.stem + '_manifest.json')
    manifest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
