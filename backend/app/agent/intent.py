"""P2 Agent 的可解释规则意图路由（不调用额外模型）。

规则优先级：
1. 命中订阅/推送/定时相关词 → SUBSCRIPTION（“电饭煲怎么预约定时”这类商品用法除外）；
2. 未命中订阅词且命中竞品/渠道对比词 → UNSUPPORTED（固定说明，不伪造能力）；
3. 用户点名动态上传 Skill、商品客服或命中商品使用/故障问法 → SKILL（进入通用工具循环）；
4. 其余默认 NEWS（委托已验收的 business_news 工作流）。
"""

from __future__ import annotations

import re
from collections.abc import Iterable

INTENT_SUBSCRIPTION = "SUBSCRIPTION"
INTENT_UNSUPPORTED = "UNSUPPORTED"
INTENT_SKILL = "SKILL"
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

_PRODUCT_HELP_WORDS: tuple[str, ...] = (
    "怎么用",
    "如何使用",
    "使用方法",
    "怎么操作",
    "如何操作",
    "不会用",
    "怎么设置",
    "怎么安装",
    "怎么连接",
    "怎么清洗",
    "怎么预约",
    "如何预约",
    "怎么定时",
    "怎么调节",
    "怎么拆",
    "怎么换",
    "怎么复位",
    "无法开机",
    "开不了机",
    "不能开机",
    "不工作",
    "没反应",
    "故障",
    "报错",
    "不加热",
    "不出水",
    "不制冷",
    "不制热",
    "说明书",
    "坏了",
    "维修",
    "售后",
)
_PRODUCT_CATEGORY_RE = re.compile(
    r"电饭煲|电压力锅|破壁机|空气炸锅|豆浆机|料理机|榨汁机|咖啡机|电水壶|"
    r"热水器|微波炉|烤箱|洗碗机|油烟机|燃气灶|净水器|饮水机|洗衣机|烘干机|"
    r"冰箱|冷柜|空调|风扇|取暖器|加湿器|除湿器|空气净化器|扫地机器人|洗地机|"
    r"吸尘器|吹风机|电动牙刷|剃须刀|按摩器|投影仪|音箱|路由器|显示器|键盘|"
    r"鼠标|摄像头|打印机|平板电脑|笔记本|台式机|手机|手表|手环|耳机|充电宝|"
    r"充电器|数据线|智能门锁|学习机|游戏机|手柄|无人机|相机|电视"
)
_PRODUCT_MODEL_RE = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?=[A-Za-z0-9][A-Za-z0-9_/-]{3,39}(?![A-Za-z0-9.]))"
    r"(?=[A-Za-z0-9_/-]*[A-Za-z])"
    r"(?=[A-Za-z0-9_/-]*\d)"
    r"[A-Za-z0-9][A-Za-z0-9_/-]*[A-Za-z0-9]"
)
_PRODUCT_SERIES_RE = re.compile(
    r"(?i)(?:iphone|ipad|macbook|airpods|apple\s*watch|galaxy|pixel|redmi|"
    r"thinkpad|ideapad|legion|surface|switch|playstation|xbox)"
    r"\s*[a-z0-9][a-z0-9 .+-]{0,24}"
)


def is_product_service_query(message: str) -> bool:
    """判断是否在询问某件具体商品的使用/故障，而不是普通商业资讯。"""
    text = _normalize(message)
    if not text or not any(word in text for word in _PRODUCT_HELP_WORDS):
        return False
    folded = text.casefold()
    if any(
        marker in folded
        for marker in ("item.jd.com", "京东", "淘宝", "天猫", "拼多多", "yangkeduo.com")
    ):
        return True
    if any(word in text for word in ("买的", "买了", "购买", "入手", "型号", "牌子", "品牌")):
        return True
    if _PRODUCT_CATEGORY_RE.search(text):
        return True
    return bool(_PRODUCT_MODEL_RE.search(text) or _PRODUCT_SERIES_RE.search(text))


def _normalize(message: str) -> str:
    return " ".join(str(message or "").strip().split())


def detect_intent(
    message: str,
    *,
    skill_terms: Iterable[tuple[str, str]] | None = None,
) -> str:
    """返回 SUBSCRIPTION / UNSUPPORTED / SKILL / NEWS；无法判定时默认 NEWS。

    `skill_terms` 为动态安装 Skill 的 `(skill_id, name)` 列表；用户消息明确
    点名其中一个时进入通用工具循环，未点名时仍保持原 NEWS 路由，避免影响
    已验收的资讯工作流。
    """
    text = _normalize(message)
    if not text:
        return INTENT_NEWS
    matched_subscription = [word for word in SUBSCRIPTION_KEYWORDS if word in text]
    product_query = is_product_service_query(text)
    # “电饭煲怎么预约定时”只是在问商品用法，不应因为含“定时”被判成订阅任务。
    if matched_subscription and not (
        product_query and set(matched_subscription) <= {"定时"}
    ):
        return INTENT_SUBSCRIPTION
    if any(pattern.search(text) for pattern in _UNSUPPORTED_PATTERNS):
        return INTENT_UNSUPPORTED
    lowered = text.lower()
    for skill_id, name in skill_terms or ():
        for term in (str(skill_id or "").strip(), str(name or "").strip()):
            if term and len(term) >= 2 and term.lower() in lowered:
                return INTENT_SKILL
    if product_query:
        return INTENT_SKILL
    return INTENT_NEWS