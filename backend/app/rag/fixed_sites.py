"""通用搜索没有可用结果时的固定来源站点检索（中国新闻网、钛媒体）。

检索链路：本地知识库 → 百度/360 通用搜索（含平台检索与通用回退） →
固定来源站点（中国新闻网、钛媒体）站内检索。

只有当前面的通用搜索没有返回可用结果（搜索为空、全部引擎失败或抓取后没有
可入库片段）时，才调用本模块：用查询关键词扫描两个站点的公开列表 / RSS /
栏目页，抓取最相关的公开文章，交给检索编排入库并回查。
仅访问公开页面（滚动新闻列表、RSS、首页/栏目页与正文页），不访问 robots
禁止的站内搜索路径，不绕过登录、验证码或访问限制。

通过本模块入库的文档来源标记为“中国新闻网（站内检索）”/“钛媒体（站内检索）”，
与已退役的历史种子批次（来源为“中国新闻网”/“钛媒体”）区分。
"""

from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Sequence

from app.core.config import settings
from app.rag.collectors import (
    CHINANEWS_SCROLL,
    TMT_CANDIDATE_PAGES,
    TMT_RSS_URL,
    _fetch_text,
    _make_session,
    parse_chinanews_article,
    parse_chinanews_links,
    parse_tmtpost_article,
    parse_tmtpost_feed,
    parse_tmtpost_links,
)
from app.rag.ingest import RawDocument

logger = logging.getLogger(__name__)

CHINANEWS_SITE_LABEL = "中国新闻网"
TMTPOST_SITE_LABEL = "钛媒体"
CHINANEWS_FALLBACK_SOURCE = "中国新闻网（站内检索）"
TMTPOST_FALLBACK_SOURCE = "钛媒体（站内检索）"

# 查询中的意图词、疑问词与泛化词：不参与站点关键词匹配。
_STOP_WORDS = frozenset(
    {
        "的", "了", "吗", "呢", "啊", "吧", "和", "与", "及", "或", "在", "是",
        "有", "向", "把", "被", "对", "为", "到", "上", "中", "下", "给", "让",
        "请问", "请", "帮我", "帮忙", "一下", "看看", "查一下", "告诉我",
        "最近", "最新", "近期", "目前", "现在", "今天", "近日", "日前", "当前",
        "最新消息", "最新资讯", "最新动态",
        "有哪些", "有什么", "有哪些", "哪些", "什么", "怎么", "怎么样", "如何",
        "多少", "是否", "为什么", "哪家", "哪个", "哪里", "能否", "可以", "是不是",
        "有没有", "以及", "还有", "关于", "有关", "相关", "对于",
        "重要", "主要", "消息", "新闻", "资讯", "动态", "情况", "事件", "信息",
        "介绍", "分析", "报告", "方面", "趋势", "发展", "影响", "问题", "内容",
        "行业", "市场", "公司", "企业", "产品", "服务", "比较", "比较好", "好",
        "推荐", "值得", "事情", "东西",
    }
)


@dataclass
class FixedSiteOutcome:
    """固定站点检索结果：待入库的原始文档、工具轨迹与错误。"""

    documents: list[RawDocument] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def extract_query_keywords(query: str) -> tuple[str, ...]:
    """用 jieba 抽取查询关键词，去掉疑问词、意图词和泛化词。"""
    text = " ".join(query.split()).strip()
    if not text:
        return ()
    try:
        import jieba

        raw_tokens = jieba.lcut(text)
    except Exception:  # noqa: BLE001 - 分词不可用时退化为按空白和标点切分
        raw_tokens = re.split(r"[^\w\u4e00-\u9fff]+", text)

    keywords: list[str] = []
    for raw in raw_tokens:
        token = raw.strip().casefold()
        if not token or token in _STOP_WORDS:
            continue
        if re.fullmatch(r"[\W_]+", token):
            continue
        # 单个汉字多为虚词或动词，信息量不足；保留英文缩写/数字。
        if len(token) == 1 and not token.isascii():
            continue
        if token not in keywords:
            keywords.append(token)
    return tuple(keywords)


def required_keyword_matches(keyword_count: int) -> int:
    """判断一篇文章是否相关所需的关键词命中数。"""
    if keyword_count <= 0:
        return 0
    return max(1, math.ceil(keyword_count * 0.6))


def keyword_match_count(title: str, content: str, keywords: Sequence[str]) -> int:
    haystack = f"{title}\n{content}".casefold()
    return sum(1 for keyword in keywords if keyword in haystack)


def is_relevant(title: str, content: str, keywords: Sequence[str]) -> bool:
    if not keywords:
        return False
    matches = keyword_match_count(title, content, keywords)
    return matches >= required_keyword_matches(len(keywords))


def _candidate_rank(
    candidates: list[tuple[str, str]], keywords: Sequence[str]
) -> list[tuple[str, str]]:
    """按标题关键词命中数排序，同分保持站点原有顺序（较新在前）。"""
    scored = [
        (keyword_match_count(title, "", keywords), index, url, title)
        for index, (url, title) in enumerate(candidates)
    ]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(url, title) for _score, _index, url, title in scored]


def _search_chinanews(
    keywords: Sequence[str],
    *,
    per_source: int,
    max_pages: int,
    delay: float,
    timeout: float,
) -> tuple[list[RawDocument], int, int]:
    """扫描中国新闻网滚动新闻列表，按关键词抓取并筛选公开文章。"""
    session = _make_session()
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        page_url = CHINANEWS_SCROLL.format(page=page)
        page_html = _fetch_text(page_url, session, timeout=timeout)
        for url, title in parse_chinanews_links(page_html, page_url):
            if url in seen:
                continue
            seen.add(url)
            candidates.append((url, title))
        if page < max_pages and delay > 0:
            time.sleep(delay)
        if len(candidates) >= 60:
            break

    ranked = _candidate_rank(candidates, keywords)
    title_matched = [
        item
        for item in ranked
        if keyword_match_count(item[1], "", keywords) > 0
    ]
    # 优先尝试标题命中的候选；没有标题命中时退回最新若干篇做正文筛选。
    attempts = (title_matched or ranked)[: max(per_source * 3, 4)]
    documents: list[RawDocument] = []
    checked = 0
    for url, _title in attempts:
        if len(documents) >= per_source:
            break
        if checked >= max(per_source * 3, 4):
            break
        checked += 1
        try:
            article_html = _fetch_text(url, session, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 单篇失败继续尝试其它候选
            logger.warning("固定站点文章失败（中国新闻网） %s：%s", url, exc)
            continue
        document = parse_chinanews_article(article_html, url)
        if document is None or len(document.content) < 120:
            continue
        if not is_relevant(document.title, document.content, keywords):
            continue
        document.source = CHINANEWS_FALLBACK_SOURCE
        documents.append(document)
        if len(documents) < per_source and delay > 0:
            time.sleep(delay)
    return documents, len(candidates), checked


def _search_tmtpost(
    keywords: Sequence[str],
    *,
    per_source: int,
    max_pages: int,
    delay: float,
    timeout: float,
) -> tuple[list[RawDocument], int, int]:
    """读取钛媒体 RSS 全文，并在首页/栏目页候选中按关键词补充抓取。"""
    session = _make_session()
    documents: list[RawDocument] = []
    seen_urls: set[str] = set()
    candidates: list[tuple[str, str]] = []
    checked = 0

    try:
        rss_text = _fetch_text(TMT_RSS_URL, session, timeout=timeout)
        feed_documents = parse_tmtpost_feed(rss_text)
    except Exception as exc:  # noqa: BLE001 - RSS 失败时继续尝试栏目页
        logger.warning("固定站点 RSS 失败（钛媒体）：%s", exc)
        feed_documents = []

    ranked_feed = sorted(
        feed_documents,
        key=lambda doc: -keyword_match_count(doc.title, doc.content, keywords),
    )
    for document in ranked_feed:
        if len(documents) >= per_source:
            break
        if not is_relevant(document.title, document.content, keywords):
            continue
        if document.source_url:
            seen_urls.add(document.source_url)
        document.source = TMTPOST_FALLBACK_SOURCE
        documents.append(document)

    if len(documents) >= per_source:
        return documents, len(feed_documents), checked

    for page_url in TMT_CANDIDATE_PAGES[: max(1, max_pages)]:
        try:
            page_html = _fetch_text(page_url, session, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 单个列表页失败不影响其它页
            logger.warning("固定站点列表失败（钛媒体） %s：%s", page_url, exc)
            continue
        for url, title in parse_tmtpost_links(page_html, page_url):
            if url in seen_urls:
                continue
            seen_urls.add(url)
            candidates.append((url, title))
        if delay > 0:
            time.sleep(delay)

    ranked = _candidate_rank(candidates, keywords)
    title_matched = [
        item
        for item in ranked
        if keyword_match_count(item[1], "", keywords) > 0
    ]
    attempts = (title_matched or ranked)[: max(per_source * 3, 4)]
    for url, _title in attempts:
        if len(documents) >= per_source:
            break
        if checked >= max(per_source * 3, 4):
            break
        checked += 1
        try:
            article_html = _fetch_text(url, session, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 单篇失败继续尝试其它候选
            logger.warning("固定站点文章失败（钛媒体） %s：%s", url, exc)
            continue
        document = parse_tmtpost_article(article_html, url)
        if document is None or len(document.content) < 120:
            continue
        if not is_relevant(document.title, document.content, keywords):
            continue
        document.source = TMTPOST_FALLBACK_SOURCE
        documents.append(document)
        if len(documents) < per_source and delay > 0:
            time.sleep(delay)

    return documents, len(candidates) + len(feed_documents), checked


def search_fixed_sites(
    query: str,
    *,
    per_source: int | None = None,
    max_pages: int | None = None,
    delay: float = 0.2,
) -> FixedSiteOutcome:
    """到中国新闻网、钛媒体公开页面按关键词查找可入库的资讯文章。"""
    outcome = FixedSiteOutcome()
    keywords = extract_query_keywords(query)
    if not keywords:
        outcome.tool_calls.append(
            {"tool": "fixed_site_search", "status": "skipped", "reason": "no_keywords"}
        )
        return outcome

    per_source = max(1, per_source or settings.fixed_site_results_per_source)
    max_pages = max(1, max_pages or settings.fixed_site_list_pages)
    timeout = settings.fixed_site_timeout_seconds
    seen_urls: set[str] = set()

    runners = (
        (CHINANEWS_SITE_LABEL, _search_chinanews),
        (TMTPOST_SITE_LABEL, _search_tmtpost),
    )
    for label, runner in runners:
        try:
            documents, candidate_count, checked = runner(
                keywords,
                per_source=per_source,
                max_pages=max_pages,
                delay=delay,
                timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001 - 单站点失败不影响另一个站点
            message = f"固定站点检索失败（{label}）：{exc}"
            logger.warning("%s", message)
            outcome.errors.append(message)
            outcome.tool_calls.append(
                {
                    "tool": "fixed_site_search",
                    "source": label,
                    "status": "error",
                    "error": str(exc),
                }
            )
            continue

        accepted = 0
        for document in documents:
            key = (document.source_url or document.title).strip()
            if key in seen_urls:
                continue
            seen_urls.add(key)
            outcome.documents.append(document)
            accepted += 1
        outcome.tool_calls.append(
            {
                "tool": "fixed_site_search",
                "source": label,
                "status": "ok" if accepted else "empty",
                "keywords": list(keywords),
                "candidates": candidate_count,
                "checked": checked,
                "documents": accepted,
            }
        )

    if not outcome.documents and not outcome.errors:
        outcome.tool_calls.append(
            {"tool": "fixed_site_search", "status": "empty", "reason": "no_match"}
        )
    return outcome


__all__ = [
    "CHINANEWS_FALLBACK_SOURCE",
    "CHINANEWS_SITE_LABEL",
    "FixedSiteOutcome",
    "TMTPOST_FALLBACK_SOURCE",
    "TMTPOST_SITE_LABEL",
    "extract_query_keywords",
    "is_relevant",
    "keyword_match_count",
    "required_keyword_matches",
    "search_fixed_sites",
]