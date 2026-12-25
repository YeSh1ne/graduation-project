"""订阅检索的查询聚焦与结果质量排序。

订阅主题常常写成“主体 + 最新新闻 + 动态 + 财报”一长串关键词。直接整串
交给搜索引擎容易召回旧闻、站点首页和聚合页；这里把主题拆成主体与聚焦
子查询，并在抓取前对搜索结果做轻量质量排序，同时给订阅检索提供统一的
主体词提取（用于筛选真正相关的候选文档）。
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from app.search.base import SearchResult

import jieba

_SPLIT_RE = re.compile(r"[\s,，、;；/|]+")
_SUFFIX_RE = re.compile(
    r"(?:的)?(?:最新)?(?:新闻|动态|消息|资讯|热点|变化|进展|情况|汇总|追踪|跟踪|观察|速览|播报)$"
)
_PREFIX_RE = re.compile(r"^(?:最近|近期|最新|今日|本周|每日|今天)")
_URL_DATE_RE = re.compile(r"(?:/(?:19|20)\d{2}[-/]\d{1,2}[-/]\d{1,2})|(?:/(?:19|20)\d{2}\d{2}\d{2})")

_STOP_TERMS = {
    "最新",
    "新闻",
    "动态",
    "消息",
    "资讯",
    "热点",
    "变化",
    "进展",
    "情况",
    "汇总",
    "追踪",
    "跟踪",
    "观察",
    "行业",
    "公司",
    "企业",
    "集团",
    "信息",
    "报道",
    "详情",
    "介绍",
    "分析",
    "点评",
    "评论",
    "盘点",
    "精选",
    "头条",
    "要闻",
    "速览",
}

_LOW_QUALITY_HOSTS = (
    "wenku.baidu.com",
    "tieba.baidu.com",
    "zhidao.baidu.com",
    "baike.baidu.com",
    "image.baidu.com",
)
_LOW_QUALITY_TITLE_HINTS = (
    "热点小时报",
    "24小时",
    "滚动新闻",
    "首页",
    "官网",
    "大全",
    "排行榜",
    "栏目大全",
    "网站地图",
    "登录",
    "注册",
    "app下载",
    "客户端下载",
)
_LOW_QUALITY_PATH_HINTS = (
    "/search",
    "/list",
    "/channel",
    "/tag",
    "/tags",
    "/category",
    "/index",
)
_ARTICLE_PATH_HINTS = (
    ".html",
    ".htm",
    "/article/",
    "/news/",
    "/detail",
    "/content/",
    "/a/",
    "/p/",
    "/post/",
    "/202",
)
_NEWS_DOMAINS = (
    "36kr.com",
    "tmtpost.com",
    "ithome.com",
    "sina.com.cn",
    "sina.cn",
    "163.com",
    "qq.com",
    "caixin.com",
    "yicai.com",
    "cls.cn",
    "jiemian.com",
    "thepaper.cn",
    "chinanews.com",
    "chinanews.com.cn",
    "stcn.com",
    "eastmoney.com",
    "wallstreetcn.com",
    "huxiu.com",
    "ifeng.com",
    "techweb.com.cn",
    "donews.com",
    "cnbeta.com",
    "zol.com.cn",
    "sohu.com",
    "jrj.com.cn",
    "nbd.com.cn",
    "ce.cn",
    "people.com.cn",
    "xinhuanet.com",
)


def _clean_part(part: str) -> str:
    cleaned = part.strip(" \t\r\n,，、;；|")
    cleaned = _PREFIX_RE.sub("", cleaned)
    previous = None
    while cleaned and cleaned != previous:
        previous = cleaned
        cleaned = _SUFFIX_RE.sub("", cleaned).strip()
    return cleaned


def _intent_parts(query: str) -> tuple[str, list[str]]:
    normalized = " ".join(str(query or "").split())
    raw_parts = [item for item in _SPLIT_RE.split(normalized) if item.strip()]
    parts: list[str] = []
    for raw in raw_parts:
        cleaned = _clean_part(raw)
        if len(cleaned) < 2 or cleaned.casefold() in _STOP_TERMS:
            continue
        if cleaned.casefold() not in {p.casefold() for p in parts}:
            parts.append(cleaned)
    if not parts:
        return normalized, []
    return parts[0], parts[1:]


def focused_queries(query: str) -> tuple[str, list[str]]:
    """返回（主查询，聚焦子查询列表）。

    多个焦点合并为一个子查询（例如“小米公司 财报 产品发布”），避免订阅
    检索因为多次搜索 + 抓取超出 Skill 120 秒超时限制。
    """
    normalized = " ".join(str(query or "").split())
    subject, facets = _intent_parts(normalized)
    if not subject:
        return normalized, []
    extras: list[str] = []
    if facets:
        candidate = f"{subject} {' '.join(facets[:3])}".strip()
        if candidate.casefold() != normalized.casefold():
            extras.append(candidate)
    return subject, extras


def _tokens(text: str) -> list[str]:
    result: list[str] = []
    for raw in jieba.cut(text):
        token = raw.strip().casefold()
        if len(token) < 2 or token in _STOP_TERMS:
            continue
        if not re.search(r"[0-9a-z\u4e00-\u9fff]", token):
            continue
        if token not in result:
            result.append(token)
    return result


def query_terms(query: str) -> tuple[list[str], list[str]]:
    """提取用于相关性判断的关键词，以及（存在聚焦子查询时）主体必含词。"""
    subject, facets = _intent_parts(query)
    if not subject:
        return [], []
    terms: list[str] = []
    for part in [subject, *facets]:
        for token in _tokens(part):
            if token not in terms:
                terms.append(token)
    subject_terms = _tokens(subject) if facets and len(terms) > len(_tokens(subject)) else []
    return terms, subject_terms


def _result_score(result: SearchResult, terms: list[str]) -> float:
    title = (result.title or "").casefold()
    snippet = (result.snippet or "").casefold()
    text = f"{title} {snippet}"
    url = (result.url or "").strip()
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = (parts.path or "/").lower()
    score = 0.0

    if host in _LOW_QUALITY_HOSTS:
        score -= 10.0
    if path in {"", "/", "/index.html", "/index.htm"}:
        score -= 8.0
    if any(hint in title for hint in _LOW_QUALITY_TITLE_HINTS):
        score -= 5.0
    if any(hint in path for hint in _LOW_QUALITY_PATH_HINTS):
        score -= 4.0
    if any(hint in url.lower() for hint in _ARTICLE_PATH_HINTS):
        score += 2.0
    if _URL_DATE_RE.search(url):
        score += 2.0
    if any(host == domain or host.endswith(f".{domain}") for domain in _NEWS_DOMAINS):
        score += 1.5
    if terms:
        title_hits = sum(1 for term in terms if term in title)
        body_hits = sum(1 for term in terms if term in text)
        score += title_hits * 2.5 + body_hits * 1.0
    score -= max(0, int(result.rank or 1) - 1) * 0.05
    return score


def _is_obvious_non_article(result: SearchResult) -> bool:
    parts = urlsplit((result.url or "").strip())
    host = (parts.hostname or "").lower()
    path = (parts.path or "/").rstrip("/") or "/"
    return (
        path in {"/", "/index.html", "/index.htm"}
        or host in _LOW_QUALITY_HOSTS
        or any(hint in path.lower() for hint in ("/search", "/tag/", "/tags/", "/category/"))
    )


def rank_search_results(
    results: list[SearchResult],
    query: str,
    *,
    extra_queries: list[str] | None = None,
    page_budget: int | None = None,
) -> list[SearchResult]:
    """按文章形态、站点质量、关键词命中与日期线索对搜索结果排序。"""
    if not results:
        return []
    combined = " ".join([query, *(extra_queries or [])])
    terms, _ = query_terms(combined)
    ordered = sorted(
        results,
        key=lambda item: (-_result_score(item, terms), int(item.rank or 1)),
    )
    if page_budget and len(ordered) > page_budget:
        non_articles = [item for item in ordered if _is_obvious_non_article(item)]
        if non_articles and len(non_articles) < len(ordered):
            ordered = [item for item in ordered if not _is_obvious_non_article(item)]
    return ordered