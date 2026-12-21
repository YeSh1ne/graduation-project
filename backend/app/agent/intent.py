"""P2 Agent 的可解释规则意图路由（不调用额外模型）。

规则优先级：
1. 命中订阅/推送/定时相关词 → SUBSCRIPTION（交给多步工具循环处理）；
2. 未命中订阅词且命中竞品/渠道对比词 → UNSUPPORTED（固定说明，不伪造能力）；
3. 其余默认 NEWS（委托已验收的 business_news 工作流）。
"""

from __future__ import annotations

import re

INTENT_SUBSCRIPTION = "SUBSCRIPTION"
INTENT_UNSUPPORTED = "UNSUPPORTED"
INTENT_NEWS = "NEWS"

SUBSCRIPTION_KEYWORDS: tuple[str, ...] = (
    "订阅",
    "定时",
    "每天",
    "每周",
    "每月",
    "提醒我",
    "推送",
    "发到飞书",
    "暂停推送",
    "取消订阅",
    "测试消息",
    "重试投递",
    "投递记录",
)

_UNSUPPORTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"竞品"),
    re.compile(r"渠道.{0,6}(对比|分析|比较)"),
    re.compile(r"(对比|比较).{0,20}(渠道|产品|融资|布局)"),
    re.compile(r"(竞争对手|同业).{0,10}(对比|分析|比较)"),
)


def _normalize(message: str) -> str:
    return " ".join(str(message or "").strip().split())


def detect_intent(message: str) -> str:
    """返回 SUBSCRIPTION / UNSUPPORTED / NEWS；无法判定时默认 NEWS。"""
    text = _normalize(message)
    if not text:
        return INTENT_NEWS
    has_subscription_word = any(word in text for word in SUBSCRIPTION_KEYWORDS)
    if has_subscription_word:
        return INTENT_SUBSCRIPTION
    if any(pattern.search(text) for pattern in _UNSUPPORTED_PATTERNS):
        return INTENT_UNSUPPORTED
    return INTENT_NEWS