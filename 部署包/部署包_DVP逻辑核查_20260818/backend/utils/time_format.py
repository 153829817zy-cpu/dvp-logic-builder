"""统一将时间格式化为北京时间 YYYY-MM-DD HH:mm。"""
from __future__ import annotations

import re
from datetime import datetime, timezone, timedelta

BJ_TZ = timezone(timedelta(hours=8))
BEIJING_TIME_FMT = '%Y-%m-%d %H:%M'


def _to_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        if s.endswith('Z'):
            s = s[:-1] + '+00:00'
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            return None
    return None


def format_beijing_time(value) -> str | None:
    """将 datetime、Unix 时间戳或 ISO 字符串转为北京时间字符串。"""
    if value is None or value == '':
        return None
    if isinstance(value, str) and _ALREADY_FORMATTED.match(value.strip()):
        return value.strip()
    dt = _to_datetime(value)
    if dt is None:
        return str(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BJ_TZ).strftime(BEIJING_TIME_FMT)


_ALREADY_FORMATTED = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')
