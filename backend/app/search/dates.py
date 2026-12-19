"""解析搜索引擎结果中的发布时间提示与已入库时间。"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CN_TZ = ZoneInfo("Asia/Shanghai")

_ABSOLUTE_DATE = re.compile(
    r"(?P<year>\d{4})\s*(?:年|[-/])\s*(?P<month>\d{1,2})\s*(?:月|[-/])\s*(?P<day>\d{1,2})\s*日?"
    r"(?:\s*(?P<hour>\d{1,2})[:：](?P<minute>\d{2}))?"
)
_MONTH_DAY = re.compile(
    r"(?<!\d)(?P<month>\d{1,2})\s*月\s*(?P<day>\d{1,2})\s*日"
    r"(?:\s*(?P<hour>\d{1,2})[:：](?P<minute>\d{2}))?"
)
_RELATIVE = re.compile(r"(?P<num>\d+)\s*(?P<unit>分钟|小时|天)前")
_TIME = re.compile(r"(?P<hour>\d{1,2})[:：](?P<minute>\d{2})")
_DAY_WORDS = ("刚刚", "今天", "昨天", "前天")


def _aware_now(now: datetime | None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(CN_TZ)


def _date_value(
    year: int,
    month: int,
    day: int,
    hour: str | None = None,
    minute: str | None = None,
) -> datetime | None:
    try:
        if hour is None:
            return datetime(year, month, day, 23, 59, 59, tzinfo=CN_TZ)
        return datetime(
            year, month, day, int(hour), int(minute or 0), tzinfo=CN_TZ
        )
    except ValueError:
        return None


def parse_published_hint(
    value: str | None, *, now: datetime | None = None
) -> datetime | None:
    """把“2026年11月12日”“2天前”等提示解析为北京时间。

    日期型提示没有具体时刻时按当天 23:59:59 处理，避免在“最近 N 天”
    边界上把当天发布的资料误判为过期。
    """
    if not value:
        return None
    text = " ".join(str(value).split())
    if not text:
        return None
    current = _aware_now(now)

    relative = _RELATIVE.search(text)
    if relative:
        amount = int(relative.group("num"))
        unit = relative.group("unit")
        delta = {
            "分钟": timedelta(minutes=amount),
            "小时": timedelta(hours=amount),
            "天": timedelta(days=amount),
        }[unit]
        return current - delta

    for word in _DAY_WORDS:
        if word in text:
            days = {"刚刚": 0, "今天": 0, "昨天": 1, "前天": 2}[word]
            value = current - timedelta(days=days)
            matched_time = _TIME.search(text)
            if matched_time:
                value = value.replace(
                    hour=int(matched_time.group("hour")),
                    minute=int(matched_time.group("minute")),
                    second=0,
                    microsecond=0,
                )
            return value

    absolute = _ABSOLUTE_DATE.search(text)
    if absolute:
        return _date_value(
            int(absolute.group("year")),
            int(absolute.group("month")),
            int(absolute.group("day")),
            absolute.group("hour"),
            absolute.group("minute"),
        )

    month_day = _MONTH_DAY.search(text)
    if month_day:
        year = current.year
        parsed = _date_value(
            year,
            int(month_day.group("month")),
            int(month_day.group("day")),
            month_day.group("hour"),
            month_day.group("minute"),
        )
        if parsed is not None and parsed > current + timedelta(days=1):
            parsed = _date_value(
                year - 1,
                int(month_day.group("month")),
                int(month_day.group("day")),
                month_day.group("hour"),
                month_day.group("minute"),
            )
        return parsed

    return None


def parse_publish_time(value: str | None) -> datetime | None:
    """解析入库/引用元数据中的 ISO 时间，用于时效过滤。"""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CN_TZ)
    return parsed.astimezone(timezone.utc)
