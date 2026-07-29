"""RDMP 雪花 ID 工具：前端 JS 无法安全表示超过 2^53-1 的整数，需以字符串传递。"""

from typing import Any, Optional


def as_rdmp_id(value: Any) -> Optional[int]:
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def id_equals(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return False
    return str(left).strip() == str(right).strip()


def stringify_record_ids(record: dict, keys: tuple[str, ...]) -> dict:
    if not isinstance(record, dict):
        return record
    out = dict(record)
    for key in keys:
        if key in out and out[key] is not None:
            out[key] = str(out[key])
    return out


def stringify_list_ids(rows: list, keys: tuple[str, ...] = ('id', 'snapshotId', 'projectId')) -> list:
    return [stringify_record_ids(row, keys) if isinstance(row, dict) else row for row in (rows or [])]
