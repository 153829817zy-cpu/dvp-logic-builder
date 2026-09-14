"""DVP 上传文件名：保留业务原名，只追加可读时间戳。"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import unicodedata


def validate_dvp_filename(filename: str) -> str:
    """校验用于项目目录的文件名，不做 ASCII 转写，避免丢失中文原名。"""
    name = unicodedata.normalize('NFC', str(filename or '')).strip()
    if not name or name in {'.', '..'} or any(char in name for char in ('/', '\\', '\x00')):
        raise ValueError('文件名无效')
    if Path(name).name != name:
        raise ValueError('文件名无效')
    return name


def timestamped_dvp_filename(original_filename: str, *, now: datetime | None = None) -> str:
    """在扩展名前追加毫秒时间戳，例如 ``原始DVP_20260911_160412_123.xlsx``。"""
    original = validate_dvp_filename(original_filename)
    suffix = Path(original).suffix
    stem = original[:-len(suffix)] if suffix else original
    timestamp = (now or datetime.now()).strftime('%Y%m%d_%H%M%S_%f')[:-3]
    return f'{stem}_{timestamp}{suffix}'
