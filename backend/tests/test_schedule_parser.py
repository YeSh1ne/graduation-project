from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.schedule import extract_schedule_from_text, format_schedule
from app.services.subscriptions import compute_next_run


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("帮我创建一个关于新能源汽车行业动态的订阅，每天早上9点推送。", ("cron", "0 9 * * *")),
        ("每日上午9点30分更新", ("cron", "30 9 * * *")),
        ("每天晚上8点推送", ("cron", "0 20 * * *")),
        ("每天晚上8点半推送", ("cron", "30 20 * * *")),
        ("每天早上九点提醒我", ("cron", "0 9 * * *")),
        ("每天 09:05 推送", ("cron", "5 9 * * *")),
        ("每周一早上9点推送", ("cron", "0 9 * * 0")),
        ("每周日晚上8点推送", ("cron", "0 20 * * 6")),
        ("每月1号上午9点推送", ("cron", "0 9 1 * *")),
    ],
)
def test_extract_schedule_from_common_chinese_text(text: str, expected: tuple[str, str]) -> None:
    assert extract_schedule_from_text(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "每隔30分钟推送一次",
        "帮我建立一个关于小米公司的消息订阅",
        "每天9点和18点各推送一次",
        "最近人工智能行业融资事件",
        "帮我对比A公司和B公司最近一个月的渠道动作",
    ],
)
def test_extract_schedule_returns_none_when_not_explicit_or_ambiguous(text: str) -> None:
    assert extract_schedule_from_text(text) is None


def test_weekly_monday_cron_triggers_on_monday() -> None:
    # 2026-12-22 12:00 CST（周二）；APScheduler 星期字段 0=周一。
    now = datetime(2026, 12, 22, 4, 0, tzinfo=timezone.utc)
    following = compute_next_run(
        "cron", "0 9 * * 0", "Asia/Shanghai", now=now
    ).astimezone(ZoneInfo("Asia/Shanghai"))
    assert following.isoweekday() == 1
    assert (following.hour, following.minute) == (9, 0)
    assert following.date().isoformat() == "2026-12-28"


def test_format_schedule_labels() -> None:
    assert format_schedule("cron", "0 9 * * *") == "每天 09:00"
    assert format_schedule("cron", "0 9 * * 0") == "每周一 09:00"
    assert format_schedule("cron", "0 9 1 * *") == "每月1号 09:00"
    assert format_schedule("interval", "1d") == "每 1 天"