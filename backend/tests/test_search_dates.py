from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.search.dates import parse_publish_time, parse_published_hint


def test_parse_relative_and_absolute_publish_hints() -> None:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    assert parse_published_hint("2天前", now=now) == now - timedelta(days=2)
    assert parse_published_hint("3小时前", now=now) == now - timedelta(hours=3)
    assert parse_published_hint("刚刚", now=now) == now
    assert parse_published_hint("昨天 14:30", now=now) == datetime(
        2026, 12, 18, 6, 30, tzinfo=timezone.utc
    )
    assert parse_published_hint("2026年11月12日", now=now) == datetime(
        2026, 11, 12, 15, 59, 59, tzinfo=timezone.utc
    )
    assert parse_published_hint("2026-12-19", now=now) == datetime(
        2026, 12, 19, 15, 59, 59, tzinfo=timezone.utc
    )


def test_parse_publish_time_handles_offsets_naive_and_invalid() -> None:
    assert parse_publish_time("2026-12-17T10:00:00+08:00") == datetime(
        2026, 12, 17, 2, 0, tzinfo=timezone.utc
    )
    assert parse_publish_time("2026-12-17T10:00:00") == datetime(
        2026, 12, 17, 2, 0, tzinfo=timezone.utc
    )
    assert parse_publish_time("not-a-date") is None
    assert parse_publish_time(None) is None
