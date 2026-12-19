"""查询分类与检索计划。

当前阶段用可解释的关键词规则做第一版分类，避免在 8GB 显存机器上为
“选择搜索词”再加载一个模型；后续可以把规则替换为 Skill/LLM 分类器。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from app.search.service import available_engines
from app.search.platforms import select_platforms


class QueryCategory(str, Enum):
    BUSINESS_NEWS = "business_news"
    COMPANY_RESEARCH = "company_research"
    MARKET_RESEARCH = "market_research"
    PRODUCT_PRICE = "product_price"
    CUSTOMER_SERVICE = "customer_service"
    GENERAL = "general"


CATEGORY_LABELS: dict[QueryCategory, str] = {
    QueryCategory.BUSINESS_NEWS: "商业资讯",
    QueryCategory.COMPANY_RESEARCH: "公司研究",
    QueryCategory.MARKET_RESEARCH: "市场研究",
    QueryCategory.PRODUCT_PRICE: "商品/电商",
    QueryCategory.CUSTOMER_SERVICE: "客户服务",
    QueryCategory.GENERAL: "通用查询",
}

# 顺序同时作为同分时的优先级：先保障售后/订单类意图不被误判成资讯。
_KEYWORDS: tuple[tuple[QueryCategory, tuple[str, ...]], ...] = (
    (
        QueryCategory.CUSTOMER_SERVICE,
        (
            "退款",
            "退货",
            "换货",
            "发票",
            "开票",
            "订单",
            "物流",
            "快递",
            "客服",
            "工单",
            "投诉",
            "维修",
            "保修",
            "售后",
            "会员积分",
            "优惠券",
            "支付失败",
            "无法支付",
            "取消订单",
            "修改地址",
        ),
    ),
    (
        QueryCategory.PRODUCT_PRICE,
        (
            "多少钱",
            "价格",
            "报价",
            "购买",
            "想买",
            "哪里买",
            "哪家好",
            "哪个好",
            "测评",
            "评测",
            "性价比",
            "推荐",
            "值得买",
            "便宜",
            "划算",
            "好用",
            "哪个好用",
            "卖得",
            "卖什么",
            "好卖",
            "比较好卖",
            "热销",
            "销量",
            "畅销",
            "爆款",
            "热卖",
            "选品",
            "百亿补贴",
            "优惠",
            "折扣",
            "型号",
            "参数",
            "对比",
            "电商平台",
            "购物",
            "下单",
            "库存",
            "旗舰店",
            "专卖店",
            "包邮",
        ),
    ),
    (
        QueryCategory.MARKET_RESEARCH,
        (
            "市场规模",
            "市场趋势",
            "行业趋势",
            "行业规模",
            "行业报告",
            "市场份额",
            "竞争格局",
            "渗透率",
            "增长率",
            "cagr",
            "产业链",
            "市场分析",
            "行业分析",
            "pest",
            "swot",
        ),
    ),
    (
        QueryCategory.COMPANY_RESEARCH,
        (
            "公司",
            "企业",
            "集团",
            "工商",
            "成立时间",
            "注册资本",
            "法定代表人",
            "法人",
            "创始人",
            "业务范围",
            "营收",
            "营业收入",
            "净利润",
            "员工",
            "招聘",
            "股权",
            "子公司",
            "主营",
        ),
    ),
    (
        QueryCategory.BUSINESS_NEWS,
        (
            "新闻",
            "资讯",
            "最新",
            "融资",
            "投资",
            "并购",
            "政策",
            "发布",
            "财报",
            "涨价",
            "降价",
            "动向",
            "动态",
            "热点",
            "消息",
            "公告",
            "ipo",
            "上市",
        ),
    ),
)

_PRIORITY = {
    category: index
    for index, (category, _) in enumerate(_KEYWORDS)
}

_PRODUCT_DISCOVERY_HINTS = (
    "卖什么",
    "卖得",
    "好卖",
    "热销",
    "销量",
    "畅销",
    "爆款",
    "热卖",
    "选品",
    "好用",
    "哪个好用",
)


@dataclass(slots=True)
class QueryPlan:
    category: QueryCategory
    label: str
    search_query: str
    engines: tuple[str, ...]
    document_category: str
    platforms: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["category"] = self.category.value
        data["engines"] = list(self.engines)
        data["platforms"] = list(self.platforms)
        return data


def detect_category(text: str) -> QueryCategory:
    normalized = text.casefold()
    scores: dict[QueryCategory, int] = {}
    for category, keywords in _KEYWORDS:
        score = sum(normalized.count(keyword.casefold()) for keyword in keywords)
        if score:
            scores[category] = score
    if not scores:
        return QueryCategory.GENERAL
    return max(scores, key=lambda item: (scores[item], -_PRIORITY[item]))


def _is_discovery_query(text: str) -> bool:
    normalized = text.casefold()
    return any(hint in normalized for hint in _PRODUCT_DISCOVERY_HINTS)


def _augment_query(text: str, category: QueryCategory) -> str:
    normalized = text.casefold()
    if category is QueryCategory.PRODUCT_PRICE:
        if _is_discovery_query(text):
            return text
        hints = ("价格", "多少钱", "购买", "哪里买", "测评", "评测", "哪家好")
        if not any(hint in normalized for hint in hints):
            return f"{text} 价格 购买"
    if category is QueryCategory.COMPANY_RESEARCH:
        hints = ("公司", "企业", "简介", "业务", "营收", "营业收入")
        if not any(hint in normalized for hint in hints):
            return f"{text} 公司 简介"
    return text


def classify_query(text: str) -> QueryPlan:
    query = " ".join(text.split()).strip()
    if not query:
        raise ValueError("查询不能为空")
    category = detect_category(query)
    label = CATEGORY_LABELS[category]
    return QueryPlan(
        category=category,
        label=label,
        search_query=_augment_query(query, category),
        engines=available_engines(category.value),
        document_category=label,
        platforms=(
            select_platforms(query)
            if category is QueryCategory.PRODUCT_PRICE
            and not _is_discovery_query(query)
            else ()
        ),
    )


__all__ = [
    "CATEGORY_LABELS",
    "QueryCategory",
    "QueryPlan",
    "classify_query",
    "detect_category",
]
