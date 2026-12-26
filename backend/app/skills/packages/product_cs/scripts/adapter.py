"""商品客户服务 Skill：动态识别商品，按需检索公开资料并返回可核验证据。

不依赖全量商品入库，也不调用京东私有接口：
1. 从用户问题中提取商品链接、型号、品牌与品类；
2. 型号和链接都不足时直接返回 NEED_MORE_INFO，请用户补充；
3. 用百度/360 公开搜索和电商平台域名限定检索寻找商品页、说明书与使用问答；
4. 抓取公开页面，失败时仅用足够长的搜索摘要兜底；
5. 只保留能匹配该型号/商品链接的证据，证据不足返回 INSUFFICIENT_EVIDENCE。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from app.core.config import settings
from app.rag.text import clean_text
from app.search.base import SearchError, SearchNotConfigured, SearchResult
from app.search.browser import fetch_rendered_page
from app.search.crawler import FetchedPage, fetch_page, is_safe_public_url
from app.search.platforms import (
    EcommerceSearchOutcome,
    enabled_platforms,
    search_ecommerce_platforms,
)
from app.search.service import available_engines, result_dedupe_key, search_web
from app.skills.base import SkillContext

_MIN_EVIDENCE_CHARS = 30
_MAX_CONTENT_CHARS = 520
_MAX_FETCH_PAGES = 3
_MAX_BROWSER_PAGES = 1
_SEARCH_RESULTS_PER_QUERY = 6

_URL_RE = re.compile(r"https?://[^\s<>\"'，。；;！!？?）)]+")
_MODEL_HINT_RE = re.compile(
    r"(?:型号|规格型号|model)\s*[:：]?\s*([A-Za-z0-9][A-Za-z0-9._/-]{1,39})",
    re.IGNORECASE,
)
_MODEL_RE = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?=[A-Za-z0-9][A-Za-z0-9_/-]{2,39}(?![A-Za-z0-9.]))"
    r"(?=[A-Za-z0-9_/-]*[A-Za-z])"
    r"(?=[A-Za-z0-9_/-]*\d)"
    r"[A-Za-z0-9][A-Za-z0-9_/-]*[A-Za-z0-9]"
)
_NAMED_MODEL_RE = re.compile(
    r"(?i)(?:iphone|ipad|macbook|airpods|apple\s*watch|galaxy|pixel|redmi|"
    r"thinkpad|ideapad|legion|surface|switch|playstation|xbox)"
    r"\s*[a-z0-9][a-z0-9 .+-]{0,24}"
)
_CN_SERIES_RE = re.compile(
    r"(?:小米|红米|华为|荣耀|一加|真我|魅族|联想|拯救者|小新|华硕|天选|ROG)"
    r"\s*\d+[A-Za-z0-9]{0,10}(?:\s*(?:Pro|Max|Ultra|Plus|SE|Air))?",
    re.IGNORECASE,
)
_JD_SKU_RE = re.compile(
    r"item\.(?:m\.)?jd\.com/(?:product/)?(\d+)\.html", re.IGNORECASE
)
_OTHER_SKU_RE = re.compile(r"(?:[?&](?:id|goods_id)=)(\d{5,})", re.IGNORECASE)

_BRANDS: tuple[str, ...] = tuple(
    sorted(
        dict.fromkeys(
            ("美的",
            "海尔",
            "格力",
            "小米",
            "红米",
            "华为",
            "荣耀",
            "苹果",
            "戴森",
            "九阳",
            "苏泊尔",
            "徕芬",
            "飞利浦",
            "松下",
            "西门子",
            "博世",
            "方太",
            "老板",
            "华帝",
            "TCL",
            "海信",
            "长虹",
            "康佳",
            "容声",
            "小天鹅",
            "追觅",
            "石头",
            "科沃斯",
            "添可",
            "安克",
            "绿联",
            "倍思",
            "罗技",
            "雷蛇",
            "联想",
            "惠普",
            "戴尔",
            "华硕",
            "宏碁",
            "OPPO",
            "vivo",
            "一加",
            "真我",
            "魅族",
            "三星",
            "索尼",
            "JBL",
            "BOSE",
            "森海塞尔",
            "漫步者",
            "志高",
            "奥克斯",
            "荣事达",
            "小熊",
            "摩飞",
            "北鼎",
            "云米",
            "能率",
            "林内",
            "万和",
            "帅康",
            "火星人",
            "美大",
            "亿田",
            "森歌",
            "凯度",
            "东芝",
            "日立",
            "三菱",
            "大金",
            "史密斯",
            "美菱",
            "统帅",
            "卡萨帝",
            "COLMO",
            "微星",
            "技嘉",
            "七彩虹",
            "影驰",
            "金士顿",
            "闪迪",
            "致态",
            "ROG",
            "Keychron",
            "哈曼卡顿",
            "马歇尔",
            "天猫精灵",
            "小度",
            "Apple",
            "Sony",
            "Bose",
            "Dyson",
            "Philips",
            "Panasonic",
            "Siemens",
            "Bosch",
            "Midea",
            "Haier",
            "Gree",
            "Huawei",
            "Honor",
            "OnePlus",
            "realme",
            "Meizu",
            "Samsung",
            "Lenovo",
            "HP",
            "Dell",
            "ASUS",
            "Acer",
            "MSI",
            "Logitech",
            "Razer",
            "Anker",
            "UGREEN",
            "Baseus",
            "Dreame",
            "Roborock",
            "Ecovacs",
            "Tineco",
            "Marshall",
            )
        ),
        key=len,
        reverse=True,
    )
)

_CATEGORIES: tuple[str, ...] = tuple(
    sorted(
        dict.fromkeys(
            (
            "电饭煲",
            "电压力锅",
            "破壁机",
            "空气炸锅",
            "豆浆机",
            "料理机",
            "榨汁机",
            "咖啡机",
            "电水壶",
            "热水壶",
            "养生壶",
            "微波炉",
            "蒸烤箱",
            "烤箱",
            "电磁炉",
            "洗碗机",
            "消毒柜",
            "集成灶",
            "抽油烟机",
            "油烟机",
            "燃气灶",
            "燃气热水器",
            "电热水器",
            "热水器",
            "净水器",
            "饮水机",
            "垃圾处理器",
            "烘干机",
            "干衣机",
            "洗衣机",
            "冰箱",
            "冷柜",
            "空调",
            "风扇",
            "电暖器",
            "取暖器",
            "加湿器",
            "除湿器",
            "空气净化器",
            "扫地机器人",
            "洗地机",
            "吸尘器",
            "除螨仪",
            "挂烫机",
            "吹风机",
            "电动牙刷",
            "剃须刀",
            "美容仪",
            "按摩器",
            "足浴盆",
            "投影仪",
            "回音壁",
            "音箱",
            "音响",
            "路由器",
            "交换机",
            "显示器",
            "键盘",
            "鼠标",
            "摄像头",
            "打印机",
            "扫描仪",
            "平板电脑",
            "笔记本",
            "台式机",
            "手机",
            "手表",
            "手环",
            "耳机",
            "充电器",
            "充电宝",
            "移动电源",
            "数据线",
            "浴霸",
            "智能门锁",
            "门锁",
            "学习机",
            "电子书",
            "游戏机",
            "手柄",
            "无人机",
            "运动相机",
            "电视",
            )
        ),
        key=len,
        reverse=True,
    )
)

_MODEL_STOPWORDS = frozenset(
    {
        "usb3.0",
        "usb2.0",
        "usb-c",
        "type-c",
        "wifi6",
        "wifi7",
        "wi-fi6",
        "hdmi2.0",
        "hdmi2.1",
        "bluetooth5.0",
        "5g",
        "4g",
        "4k",
        "8k",
        "ipx7",
        "220v",
        "50hz",
    }
)
_MODEL_SPEC_RE = re.compile(
    r"^\d+(?:\.\d+)?(?:w|v|a|mah|hz|ghz|ml|l|cm|mm|kg|g|寸|英寸)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ProductIdentity:
    brand: str = ""
    category: str = ""
    model: str = ""
    sku: str = ""
    product_url: str = ""

    def terms(self) -> list[str]:
        values: list[str] = []
        for value in (self.model, self.brand, self.category):
            if value and value not in values:
                values.append(value)
        return values

    def search_text(self) -> str:
        parts = [self.model, self.brand, self.category]
        return " ".join(dict.fromkeys(item for item in parts if item)).strip()

    def label(self) -> str:
        parts = [self.brand, self.model, self.category]
        label = " ".join(dict.fromkeys(item for item in parts if item)).strip()
        if label:
            return label
        return self.sku or self.product_url or "该商品"


@dataclass
class _Candidate:
    result: SearchResult
    evidence_kind: str
    anchor: bool = False


@dataclass
class _SearchCollection:
    candidates: list[_Candidate] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _contains_term(text: str, term: str) -> bool:
    if not text or not term:
        return False
    folded = text.casefold()
    needle = term.casefold()
    if term.isascii():
        return bool(
            re.search(
                rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])",
                folded,
            )
        )
    return needle in folded


def _extract_url(text: str) -> str:
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?)]}，。；：！？）】")
        if is_safe_public_url(url):
            return url
    return ""


def _extract_sku(url: str) -> str:
    if not url:
        return ""
    match = _JD_SKU_RE.search(url)
    if match:
        return match.group(1)
    match = _OTHER_SKU_RE.search(url)
    return match.group(1) if match else ""


def _valid_model(value: str) -> bool:
    token = value.strip().strip("._/-")
    if len(token) < 2 or len(token) > 40:
        return False
    folded = token.casefold()
    if folded in _MODEL_STOPWORDS or _MODEL_SPEC_RE.fullmatch(folded):
        return False
    return any(ch.isalpha() for ch in token) or any(ch.isdigit() for ch in token)


def _extract_model(text: str) -> str:
    hint = _MODEL_HINT_RE.search(text)
    if hint and _valid_model(hint.group(1)):
        return hint.group(1).strip().strip("._/-")
    for match in _MODEL_RE.finditer(text):
        candidate = match.group(0)
        if _valid_model(candidate):
            return candidate
    named = _NAMED_MODEL_RE.search(text)
    if named:
        value = named.group(0).strip().rstrip(".,;:!?，。；：！？")
        if len(value) >= 2:
            return value
    series = _CN_SERIES_RE.search(text)
    if series:
        value = series.group(0).strip().rstrip(".,;:!?，。；：！？")
        if len(value) >= 2:
            return value
    return ""


def _extract_brand(text: str) -> str:
    for brand in _BRANDS:
        if _contains_term(text, brand):
            return brand
    match = re.search(r"(?:品牌|牌子)\s*[:：]?\s*([\u4e00-\u9fffA-Za-z0-9]{2,12})", text)
    return match.group(1) if match else ""


def _extract_category(text: str) -> str:
    for category in _CATEGORIES:
        if category in text:
            return category
    return ""


def extract_product_identity(query: str) -> ProductIdentity:
    """从自然语言问题中提取商品链接、SKU、型号、品牌与品类。"""
    text = str(query or "").strip()
    url = _extract_url(text)
    plain = _URL_RE.sub(" ", text)
    plain = " ".join(plain.split())
    return ProductIdentity(
        brand=_extract_brand(plain),
        category=_extract_category(plain),
        model=_extract_model(plain),
        sku=_extract_sku(url),
        product_url=url,
    )


def _platform_from_url(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith("jd.com"):
        return "jd"
    if host.endswith("taobao.com") or host.endswith("tmall.com"):
        return "taobao"
    if host.endswith("pinduoduo.com") or host.endswith("yangkeduo.com"):
        return "pdd"
    return ""


def _target_platforms(query: str, product_url: str) -> tuple[str, ...]:
    if not settings.ecommerce_enabled:
        return ()
    available = tuple(profile.key for profile in enabled_platforms())
    if not available:
        return ()
    from_url = _platform_from_url(product_url)
    if from_url and from_url in available:
        return (from_url,)
    folded = query.casefold()
    explicit: list[str] = []
    if "京东" in folded or re.search(r"\bjd\b", folded):
        explicit.append("jd")
    if "淘宝" in folded or "天猫" in folded or "taobao" in folded or "tmall" in folded:
        explicit.append("taobao")
    if "拼多多" in folded or "pinduoduo" in folded or "yangkeduo" in folded:
        explicit.append("pdd")
    chosen = tuple(item for item in explicit if item in available)
    if chosen:
        return chosen
    if "jd" in available:
        return ("jd",)
    return (available[0],)


def _collect_candidates(
    identity: ProductIdentity,
    query: str,
    limit: int,
) -> _SearchCollection:
    collection = _SearchCollection()
    seen: set[str] = set()

    def add(result: SearchResult, kind: str, *, anchor: bool = False) -> None:
        url = (result.url or "").strip()
        if not url or not is_safe_public_url(url):
            return
        key = result_dedupe_key(url)
        if not key or key in seen:
            return
        seen.add(key)
        collection.candidates.append(
            _Candidate(result=result, evidence_kind=kind, anchor=anchor)
        )

    if identity.product_url:
        add(
            SearchResult(
                title="用户提供的商品链接",
                url=identity.product_url,
                source=_platform_from_url(identity.product_url) or "用户链接",
                snippet="",
                platform=_platform_from_url(identity.product_url),
            ),
            "product_page",
            anchor=True,
        )

    base = identity.search_text() or identity.sku
    if not base:
        return collection

    generic_queries = [f"{base} 说明书 使用方法"]
    if limit > 1:
        generic_queries.append(f"{base} 使用问题 评价")
    engines = available_engines("general")
    for search_query in generic_queries:
        collection.queries.append(search_query)
        kind = "manual_or_usage" if "说明书" in search_query else "review_or_qa"
        try:
            rows = search_web(
                search_query,
                category="general",
                engines=engines,
                per_engine=max(3, min(5, limit + 2)),
                max_results=_SEARCH_RESULTS_PER_QUERY,
            )
        except SearchNotConfigured as exc:
            collection.errors.append(f"搜索未配置：{exc}")
            continue
        except SearchError as exc:
            collection.errors.append(f"搜索失败：{exc}")
            continue
        except Exception as exc:  # noqa: BLE001 - 单个查询失败不影响证据收集
            collection.errors.append(f"搜索异常：{exc}")
            continue
        for item in rows:
            add(item, kind)

    platforms = _target_platforms(query, identity.product_url)
    collection.platforms = list(platforms)
    if platforms:
        try:
            outcome: EcommerceSearchOutcome = search_ecommerce_platforms(
                base,
                platforms=platforms,
                engines=available_engines("product_price"),
                per_platform=2,
                max_results=max(2, min(5, limit)),
            )
        except Exception as exc:  # noqa: BLE001 - 平台限定检索失败保留通用搜索结果
            collection.errors.append(f"平台商品页检索失败：{exc}")
        else:
            if outcome.platforms:
                collection.platforms = list(outcome.platforms)
            for error in outcome.errors[:2]:
                collection.errors.append(error[:240])
            for item in outcome.results:
                add(item, "product_page")

    return collection


def _excerpt(content: str, terms: list[str], max_chars: int = _MAX_CONTENT_CHARS) -> str:
    text = clean_text(content)
    if not text:
        return ""
    folded = text.casefold()
    positions: list[int] = []
    for term in terms:
        if not term:
            continue
        pos = folded.find(term.casefold())
        if pos >= 0:
            positions.append(pos)
    if positions:
        pos = min(positions)
        start = max(0, pos - 120)
        return text[start : start + max_chars]
    return text[:max_chars]


def _score_evidence(
    *,
    title: str,
    content: str,
    url: str,
    identity: ProductIdentity,
    evidence_kind: str,
    anchor: bool,
) -> tuple[float, bool]:
    text = f"{title}\n{content}\n{url}".casefold()
    model_hit = bool(identity.model and identity.model.casefold() in text)
    sku_hit = bool(identity.sku and identity.sku in url)
    if not anchor:
        if identity.model:
            if not (model_hit or sku_hit):
                return 0.0, False
        elif identity.sku:
            if not sku_hit:
                return 0.0, False
        else:
            # 没有型号/链接锚点时，无法确认资料属于同一商品，直接拒绝。
            return 0.0, False

    score = 0.35
    if model_hit or sku_hit:
        score += 0.35
    if identity.brand and identity.brand.casefold() in text:
        score += 0.1
    if identity.category and identity.category.casefold() in text:
        score += 0.1
    if anchor:
        score += 0.1
    if evidence_kind == "manual_or_usage":
        score += 0.05
    elif evidence_kind == "product_page":
        score += 0.03
    if len(content) >= 120:
        score += 0.05
    return round(min(0.98, score), 3), True


def _evidence_from_page(
    page: FetchedPage,
    candidate: _Candidate,
    identity: ProductIdentity,
) -> dict[str, Any] | None:
    content = _excerpt(page.content, identity.terms())
    if len(content) < _MIN_EVIDENCE_CHARS:
        return None
    title = clean_text(page.title) or candidate.result.title or "未命名商品资料"
    score, accepted = _score_evidence(
        title=title,
        content=content,
        url=page.url,
        identity=identity,
        evidence_kind=candidate.evidence_kind,
        anchor=candidate.anchor,
    )
    if not accepted:
        return None
    return {
        "title": title[:200],
        "source": (page.source or candidate.result.source or urlsplit(page.url).hostname or "公开网页")[:120],
        "source_url": page.url,
        "content": content,
        "relevance": score,
        "evidence_kind": candidate.evidence_kind,
        "from_snippet": False,
    }


def _evidence_from_snippet(
    candidate: _Candidate,
    identity: ProductIdentity,
) -> dict[str, Any] | None:
    snippet = clean_text(candidate.result.snippet or "")
    if len(snippet) < _MIN_EVIDENCE_CHARS:
        return None
    content = _excerpt(snippet, identity.terms())
    title = clean_text(candidate.result.title) or "搜索结果摘要"
    score, accepted = _score_evidence(
        title=title,
        content=content,
        url=candidate.result.url,
        identity=identity,
        evidence_kind=candidate.evidence_kind,
        anchor=candidate.anchor,
    )
    if not accepted:
        return None
    if candidate.anchor:
        score = min(0.98, score - 0.05)
    return {
        "title": title[:200],
        "source": (
            candidate.result.source
            or candidate.result.platform
            or urlsplit(candidate.result.url).hostname
            or "搜索结果"
        )[:120],
        "source_url": candidate.result.url,
        "content": content,
        "relevance": round(score, 3),
        "evidence_kind": candidate.evidence_kind,
        "from_snippet": True,
    }


def _dedupe_and_sort(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_url: dict[str, dict[str, Any]] = {}
    for item in evidence:
        key = result_dedupe_key(str(item.get("source_url") or ""))
        if not key:
            continue
        existing = by_url.get(key)
        if existing is None or float(item.get("relevance") or 0) > float(
            existing.get("relevance") or 0
        ):
            by_url[key] = item
    return sorted(
        by_url.values(),
        key=lambda item: (
            -float(item.get("relevance") or 0),
            1 if item.get("from_snippet") else 0,
            len(str(item.get("content") or "")),
        ),
    )


def _empty_product(identity: ProductIdentity) -> dict[str, Any]:
    return {
        "brand": identity.brand,
        "category": identity.category,
        "model": identity.model,
        "sku": identity.sku,
        "product_url": identity.product_url,
        "keywords": identity.terms(),
    }


def _need_more_info(identity: ProductIdentity) -> dict[str, Any]:
    return {
        "status": "OK",
        "outcome": "NEED_MORE_INFO",
        "message": (
            "无法确认具体商品：请补充品牌和型号（例如“美的 MB-FB40Simple101”），"
            "或直接提供商品链接。只有品牌或品类时无法区分具体型号，"
            "系统不会用其他型号的资料代替回答。"
        ),
        "product": _empty_product(identity),
        "results": [],
        "diagnostics": {
            "queries": [],
            "candidate_count": 0,
            "fetched_pages": 0,
            "browser_pages": 0,
            "snippet_fallbacks": 0,
            "platforms": [],
            "missing_fields": ["型号或商品链接"],
            "errors": [],
        },
    }


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    query = str(arguments["query"]).strip()
    limit = max(1, min(5, int(arguments.get("limit", 3))))
    use_browser = bool(arguments.get("use_browser", True))
    identity = extract_product_identity(query)
    if not identity.product_url and not identity.model:
        return _need_more_info(identity)

    collection = _collect_candidates(identity, query, limit)
    errors = list(collection.errors)
    fetch_budget = min(limit, _MAX_FETCH_PAGES)
    browser_budget = _MAX_BROWSER_PAGES if use_browser else 0
    fetched_pages = 0
    browser_pages = 0
    snippet_fallbacks = 0
    evidence: list[dict[str, Any]] = []

    max_candidates = max(limit * 2, 4)
    for candidate in collection.candidates[:max_candidates]:
        if len(evidence) >= limit * 2:
            break
        url = candidate.result.url
        page: FetchedPage | None = None
        if fetched_pages < fetch_budget:
            fetched_pages += 1
            try:
                page = fetch_page(url)
            except Exception as exc:  # noqa: BLE001 - 单个页面失败不影响其它候选
                errors.append(f"抓取失败 {url}：{exc}")
        if page is None and browser_pages < browser_budget:
            browser_pages += 1
            try:
                page = fetch_rendered_page(url)
            except Exception as exc:  # noqa: BLE001 - 浏览器失败后仍可摘要兜底
                errors.append(f"浏览器抓取失败 {url}：{exc}")

        if page is not None:
            item = _evidence_from_page(page, candidate, identity)
            if item is not None:
                evidence.append(item)
        else:
            item = _evidence_from_snippet(candidate, identity)
            if item is not None:
                snippet_fallbacks += 1
                evidence.append(item)

    ranked = _dedupe_and_sort(evidence)[:limit]
    diagnostics = {
        "queries": collection.queries,
        "candidate_count": len(collection.candidates),
        "fetched_pages": fetched_pages,
        "browser_pages": browser_pages,
        "snippet_fallbacks": snippet_fallbacks,
        "platforms": collection.platforms,
        "missing_fields": [],
        "errors": [str(item)[:240] for item in errors[:5]],
    }
    if ranked:
        return {
            "status": "OK",
            "outcome": "EVIDENCE_FOUND",
            "message": (
                f"已识别商品“{identity.label()}”，找到 {len(ranked)} 条公开资料。"
                "请只依据 results 中的内容回答，并标注标题与来源链接；"
                "操作步骤和参数优先依据说明书或商品页，评论仅作补充；"
                "资料没有覆盖的部分必须明确说明无法确认。"
            ),
            "product": _empty_product(identity),
            "results": ranked,
            "diagnostics": diagnostics,
        }

    error_hint = ""
    if errors:
        error_hint = "检索或页面访问遇到异常（可能是平台访问限制），"
    return {
        "status": "OK",
        "outcome": "INSUFFICIENT_EVIDENCE",
        "message": (
            f"已识别商品“{identity.label()}”，但{error_hint}"
            "没有检索到该型号足够可靠的公开资料，当前无法回答。"
            "请不要根据常识或相似型号猜测；可以补充商品链接、说明书，"
            "或稍后重试。"
        ),
        "product": _empty_product(identity),
        "results": [],
        "diagnostics": diagnostics,
    }