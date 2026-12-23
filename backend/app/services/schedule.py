"""中文自然语言调度解析与展示。

只解析带明确周期和具体时刻的常见表达（如“每天早上 9 点”“每周一 9:30”），
用于在智能体调用 `subscription_manage` 前做确定性纠偏，避免模型把
“每天 9 点”误写成“从现在起间隔 1 天”。无法确定时返回 None，交给工具
参数校验和模型自行处理。
"""

from __future__ import annotations

import re

_NUM = r"(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
_TIME_PATTERN = rf"(?:{_NUM}\s*[:：]\s*{_NUM}|{_NUM}\s*点(?:\s*半|\s*{_NUM}\s*分?)?)"
_PERIOD = r"(?:凌晨|早上|早晨|上午|中午|下午|傍晚|晚上|夜里|夜间|晚间)"

_COLON_TIME = re.compile(rf"(?P<hour>{_NUM})\s*[:：]\s*(?P<minute>{_NUM})")
_DIAN_TIME = re.compile(
    rf"(?P<hour>{_NUM})\s*点(?:\s*(?P<half>半)|(?:\s*(?P<minute>{_NUM})\s*分?))?"
)
_DAILY_RE = re.compile(
    rf"(?:每天|每日|天天)\s*的?\s*(?P<period>{_PERIOD})?\s*(?P<time>{_TIME_PATTERN})"
)
_WEEKLY_RE = re.compile(
    rf"每(?:周|星期|礼拜)\s*(?P<weekday>[一二三四五六日天1-7])\s*"
    rf"(?P<period>{_PERIOD})?\s*(?P<time>{_TIME_PATTERN})"
)
_MONTHLY_RE = re.compile(
    rf"每(?:个)?月\s*(?P<day>{_NUM})\s*(?:号|日)\s*"
    rf"(?P<period>{_PERIOD})?\s*(?P<time>{_TIME_PATTERN})"
)
_TIME_TOKEN_RE = re.compile(_TIME_PATTERN)
_SENTENCE_SPLIT_RE = re.compile(r"[。；;！!？?\n]")

_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_WEEKDAY_DIGITS = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_WEEKDAY_LABELS = ("一", "二", "三", "四", "五", "六", "日")


def _to_int(token: str) -> int | None:
    value = str(token or "").strip()
    if not value:
        return None
    if value.isdigit():
        return int(value)
    if value == "十":
        return 10
    if "十" in value:
        left, _, right = value.partition("十")
        if left and left not in _CN_DIGITS:
            return None
        if right and right not in _CN_DIGITS:
            return None
        tens = _CN_DIGITS[left] if left else 1
        ones = _CN_DIGITS[right] if right else 0
        return tens * 10 + ones
    if len(value) == 1 and value in _CN_DIGITS:
        return _CN_DIGITS[value]
    return None


def _parse_time(text: str) -> tuple[int, int] | None:
    match = _COLON_TIME.fullmatch(text.strip())
    if match:
        hour = _to_int(match.group("hour"))
        minute = _to_int(match.group("minute"))
    else:
        match = _DIAN_TIME.fullmatch(text.strip())
        if not match:
            return None
        hour = _to_int(match.group("hour"))
        if match.group("half"):
            minute = 30
        elif match.group("minute"):
            minute = _to_int(match.group("minute"))
        else:
            minute = 0
    if hour is None or minute is None:
        return None
    return hour, minute


def _apply_period(hour: int, period: str | None) -> int | None:
    if not 0 <= hour <= 24:
        return None
    if period in {"下午", "傍晚"} and 1 <= hour <= 11:
        hour += 12
    elif period in {"晚上", "夜里", "夜间", "晚间"}:
        if 1 <= hour <= 11:
            hour += 12
        elif hour == 12:
            hour = 0
    elif period == "中午" and 1 <= hour <= 5:
        hour += 12
    elif period in {"凌晨", "早上", "早晨", "上午"} and hour == 12:
        hour = 0
    if hour == 24:
        hour = 0
    return hour if 0 <= hour < 24 else None


def _build_cron(match: re.Match[str], kind: str) -> tuple[str, str] | None:
    parsed_time = _parse_time(match.group("time"))
    if parsed_time is None:
        return None
    hour, minute = parsed_time
    hour = _apply_period(hour, match.groupdict().get("period"))
    if hour is None or not 0 <= minute <= 59:
        return None

    day, month, weekday = "*", "*", "*"
    if kind == "weekly":
        raw_weekday = str(match.group("weekday"))
        if raw_weekday.isdigit():
            value = int(raw_weekday)
            if not 1 <= value <= 7:
                return None
            weekday = str(value - 1)
        elif raw_weekday in _WEEKDAY_DIGITS:
            weekday = str(_WEEKDAY_DIGITS[raw_weekday])
        else:
            return None
    elif kind == "monthly":
        value = _to_int(match.group("day"))
        if value is None or not 1 <= value <= 31:
            return None
        day = str(value)
    return "cron", f"{minute} {hour} {day} {month} {weekday}"


def extract_schedule_from_text(text: str) -> tuple[str, str] | None:
    """从当前用户消息中提取明确的周期性时刻；有歧义或无匹配时返回 None。

    返回值使用 APScheduler 的星期编号（0=周一，6=周日），可直接传给
    `compute_next_run("cron", ...)`。
    """
    raw = str(text or "")
    candidates: list[tuple[str, re.Match[str]]] = []
    for kind, pattern in (
        ("daily", _DAILY_RE),
        ("weekly", _WEEKLY_RE),
        ("monthly", _MONTHLY_RE),
    ):
        match = pattern.search(raw)
        if match is not None:
            candidates.append((kind, match))
    if len(candidates) != 1:
        return None

    kind, match = candidates[0]
    sentence = next(
        (
            part
            for part in _SENTENCE_SPLIT_RE.split(raw)
            if match.group(0) in part
        ),
        raw,
    )
    # 同一句中给出多个时刻（如“每天 9 点和 18 点”）时无法用单条 Cron 表示，交给模型追问或拆分。
    if len(_TIME_TOKEN_RE.findall(sentence)) != 1:
        return None
    return _build_cron(match, kind)


def format_schedule(schedule_type: str, schedule_expr: str) -> str:
    """把调度配置转为简短中文说明，用于预览与结果提示。"""
    expression = str(schedule_expr or "").strip()
    if schedule_type == "interval":
        match = re.fullmatch(r"(\d+)([smhd]?)", expression)
        if not match:
            return f"间隔 {expression}"
        unit = {"": "秒", "s": "秒", "m": "分钟", "h": "小时", "d": "天"}[
            match.group(2)
        ]
        return f"每 {int(match.group(1))} {unit}"
    parts = expression.split()
    if len(parts) == 5 and parts[0].isdigit() and parts[1].isdigit():
        minute, hour, day, month, weekday = parts
        clock = f"{int(hour):02d}:{int(minute):02d}"
        if day == "*" and month == "*":
            if weekday == "*":
                return f"每天 {clock}"
            if weekday.isdigit() and 0 <= int(weekday) <= 6:
                return f"每周{_WEEKDAY_LABELS[int(weekday)]} {clock}"
        if month == "*" and weekday == "*" and day.isdigit():
            return f"每月{int(day)}号 {clock}"
    return f"Cron {expression}"