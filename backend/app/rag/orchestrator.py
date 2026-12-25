"""知识库优先、搜索兜底的检索编排。

流程：先查本地 Chroma 知识库；没有达到阈值的片段时，才调用查询分类、
通用搜索（百度/360 搜索引擎爬虫，百度优先、360 兜底）、公开网页抓取、
清洗入库，再限定在新入库文档中回查。

如果通用搜索（含电商平台检索及通用搜索回退）没有取得可用结果——搜索为空、
全部引擎失败或抓取后没有可入库片段——则降级到固定来源站点（中国新闻网、
钛媒体）的公开列表 / RSS / 栏目页，按查询关键词查找相关文章并入库回查。
所有步骤都会记录为 tool_calls，便于 Agent 审计与论文复现。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import select

from app.agent.query_router import QueryCategory, QueryPlan, classify_query
from app.core.config import settings
from app.db import SessionLocal
from app.db.models import Document
from app.rag.fixed_sites import search_fixed_sites
from app.rag.ingest import RawDocument, ingest_document
from app.rag.retriever import RetrievedChunk, retrieve
from app.rag.text import clean_text, sha256_text
from app.search.base import SearchError, SearchNotConfigured, SearchResult
from app.search.browser import fetch_rendered_page
from app.search.crawler import fetch_page, save_snapshot
from app.search.dates import parse_published_hint
from app.search.platforms import search_ecommerce_platforms
from app.search.quality import rank_search_results
from app.search.service import available_engines, result_dedupe_key, search_web

logger = logging.getLogger(__name__)


@dataclass
class SearchOutcome:
    chunks: list[RetrievedChunk] = field(default_factory=list)
    mode: Literal["kb", "web", "none"] = "none"
    category: str | None = None
    search_query: str | None = None
    engines: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    search_results: int = 0
    fetched_pages: int = 0
    ingested_documents: int = 0
    errors: list[str] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


def _document_id_by_url(url: str) -> int | None:
    with SessionLocal() as db:
        return db.scalar(select(Document.id).where(Document.source_url == url))


def _document_id_by_hash(content_hash: str) -> int | None:
    with SessionLocal() as db:
        return db.scalar(
            select(Document.id).where(Document.content_hash == content_hash)
        )


def _append_search_calls(
    calls: list[dict[str, Any]],
    question: str,
    plan: QueryPlan,
) -> None:
    calls.append(
        {
            "tool": "query_router",
            "query": question,
            "category": plan.category.value,
            "label": plan.label,
            "search_query": plan.search_query,
            "engines": list(plan.engines),
            "platforms": list(plan.platforms),
        }
    )


def _kb_is_sufficient(plan: QueryPlan, chunks: list[RetrievedChunk]) -> bool:
    """知识库片段是否足够可信，可以直接回答而不再联网检索。"""
    if not chunks:
        return False
    if plan.category is QueryCategory.PRODUCT_PRICE:
        return False
    return max(chunk.score for chunk in chunks) >= settings.rag_kb_strong_score


def _save_search_snippet(
    result: SearchResult,
    plan: QueryPlan,
    *,
    calls: list[dict[str, Any]],
    errors: list[str],
) -> tuple[bool, int | None, int | None]:
    """页面抓取失败时，把搜索结果摘要作为兜底文档入库。

    返回 (是否尝试兜底, document_id, 新切片数)。摘要来自搜索结果，
    因此来源标记会带“搜索摘要”，在页面上也能与完整正文区分。
    """
    snippet = clean_text(result.snippet)
    if (
        not settings.search_snippet_fallback
        or len(snippet) < settings.search_snippet_min_chars
    ):
        return False, None, None

    raw = RawDocument(
        title=clean_text(result.title) or "未命名搜索结果",
        content=snippet,
        source=f"{result.source or result.platform or 'Web'}（搜索摘要）",
        source_url=result.url,
        publish_time=parse_published_hint(result.published_hint),
        category=plan.document_category,
    )
    try:
        pieces = ingest_document(raw, default_category=plan.document_category)
    except Exception as exc:  # noqa: BLE001 - 摘要兜底失败不影响其它结果
        logger.warning("摘要入库失败 %s：%s", result.url, exc)
        errors.append(f"摘要入库失败 {result.url}: {exc}")
        calls.append(
            {
                "tool": "web_fetch",
                "url": result.url,
                "status": "snippet_ingest_error",
                "error": str(exc),
            }
        )
        return True, None, None

    content_hash = sha256_text(snippet)
    document_id = _document_id_by_hash(content_hash)
    calls.append(
        {
            "tool": "web_fetch",
            "url": result.url,
            "status": (
                "snippet_ingested" if pieces is not None else "snippet_duplicate"
            ),
            "document_id": document_id,
            "chunks": pieces,
            "platform": result.platform or None,
        }
    )
    return True, document_id, pieces


def _ingest_search_results(
    question: str,
    results: list[SearchResult],
    plan: QueryPlan,
    *,
    top_k: int | None,
    max_pages: int | None,
    calls: list[dict[str, Any]],
    errors: list[str],
    use_browser: bool = True,
) -> tuple[list[RetrievedChunk], int, int, int]:
    """抓取搜索结果并入库；返回 (回查片段, 抓取页数, 新入库数, 搜索命中数)."""
    page_budget = (
        settings.search_fetch_max_pages if max_pages is None else max_pages
    )
    page_budget = max(0, page_budget)
    render_budget = (
        max(0, settings.search_browser_max_pages)
        if use_browser and settings.search_fetch_enabled and settings.search_browser_enabled
        else 0
    )
    fetched = 0
    rendered = 0
    ingested = 0
    document_ids: list[int] = []
    seen_urls: set[str] = set()

    for result in results:
        key = result_dedupe_key(result.url)
        if not key or key in seen_urls:
            continue
        seen_urls.add(key)

        existing_id = _document_id_by_url(result.url)
        if existing_id is not None:
            document_ids.append(existing_id)
            calls.append(
                {
                    "tool": "web_fetch",
                    "url": result.url,
                    "status": "reused",
                    "document_id": existing_id,
                }
            )
            continue

        if fetched >= page_budget:
            break

        fetched += 1
        try:
            page = fetch_page(result.url)
        except Exception as exc:  # noqa: BLE001 - 单个网页失败不影响其它结果
            logger.warning("抓取失败 %s：%s", result.url, exc)
            errors.append(f"抓取失败 {result.url}: {exc}")
            calls.append(
                {
                    "tool": "web_fetch",
                    "url": result.url,
                    "status": "error",
                    "error": str(exc),
                }
            )
            if settings.search_fetch_delay_seconds > 0:
                time.sleep(settings.search_fetch_delay_seconds)
            continue

        browser_attempted = False
        if page is None and rendered < render_budget:
            rendered += 1
            browser_attempted = True
            try:
                page = fetch_rendered_page(result.url)
            except Exception as exc:  # noqa: BLE001 - 浏览器失败后继续摘要兜底
                logger.warning("浏览器渲染失败 %s：%s", result.url, exc)
                errors.append(f"浏览器渲染失败 {result.url}: {exc}")
                calls.append(
                    {
                        "tool": "web_fetch",
                        "url": result.url,
                        "status": "browser_error",
                        "error": str(exc),
                    }
                )
            else:
                if page is None:
                    calls.append(
                        {
                            "tool": "web_fetch",
                            "url": result.url,
                            "status": "browser_empty",
                        }
                    )
            if settings.search_fetch_delay_seconds > 0:
                time.sleep(settings.search_fetch_delay_seconds)

        if page is None:
            used_snippet, document_id, pieces = _save_search_snippet(
                result,
                plan,
                calls=calls,
                errors=errors,
            )
            if used_snippet:
                if document_id is not None:
                    document_ids.append(document_id)
                if pieces is not None:
                    ingested += 1
            else:
                calls.append(
                    {
                        "tool": "web_fetch",
                        "url": result.url,
                        "status": "skipped",
                    }
                )
            if settings.search_fetch_delay_seconds > 0:
                time.sleep(settings.search_fetch_delay_seconds)
            continue

        renderer = "browser" if browser_attempted else "http"
        snapshot_path: str | None = None
        try:
            snapshot_path = str(save_snapshot(page.url, page.raw_html))
        except Exception as exc:  # noqa: BLE001 - 快照失败不影响正文入库
            logger.warning("保存快照失败 %s：%s", page.url, exc)

        raw = RawDocument(
            title=page.title,
            content=page.content,
            source=page.source or result.source or "Web",
            source_url=page.url,
            publish_time=page.publish_time or parse_published_hint(result.published_hint),
            category=plan.document_category,
        )
        try:
            pieces = ingest_document(
                raw, default_category=plan.document_category
            )
        except Exception as exc:  # noqa: BLE001 - 单篇入库失败不拖垮整轮检索
            logger.warning("入库失败 %s：%s", page.url, exc)
            errors.append(f"入库失败 {page.url}: {exc}")
            calls.append(
                {
                    "tool": "web_fetch",
                    "url": page.url,
                    "status": "ingest_error",
                    "error": str(exc),
                    "renderer": renderer,
                }
            )
            if settings.search_fetch_delay_seconds > 0:
                time.sleep(settings.search_fetch_delay_seconds)
            continue

        content_hash = sha256_text(clean_text(page.content))
        document_id = _document_id_by_hash(content_hash)
        if document_id is not None:
            document_ids.append(document_id)
        if pieces is not None:
            ingested += 1

        calls.append(
            {
                "tool": "web_fetch",
                "url": page.url,
                "status": "ingested" if pieces is not None else "duplicate",
                "document_id": document_id,
                "chunks": pieces,
                "snapshot": snapshot_path,
                "renderer": renderer,
            }
        )
        if settings.search_fetch_delay_seconds > 0:
            time.sleep(settings.search_fetch_delay_seconds)

    unique_ids = sorted(set(document_ids))
    if not unique_ids:
        return [], fetched, ingested, len(results)

    chunks = retrieve(
        question,
        top_k=top_k,
        min_score=0.0,
        document_ids=unique_ids,
    )
    calls.append(
        {
            "tool": "kb_refresh",
            "document_ids": unique_ids,
            "hits": len(chunks),
        }
    )
    return chunks, fetched, ingested, len(results)


def _ingest_fixed_site_documents(
    question: str,
    documents: list[RawDocument],
    plan: QueryPlan,
    *,
    top_k: int | None,
    calls: list[dict[str, Any]],
    errors: list[str],
) -> tuple[list[RetrievedChunk], int]:
    """把固定站点命中的文章入库，并限定在这些新文档中回查。"""
    document_ids: list[int] = []
    ingested = 0
    for raw in documents:
        existing_id = (
            _document_id_by_url(raw.source_url) if raw.source_url else None
        )
        if existing_id is not None:
            document_ids.append(existing_id)
            calls.append(
                {
                    "tool": "web_fetch",
                    "url": raw.source_url,
                    "status": "reused",
                    "document_id": existing_id,
                }
            )
            continue
        try:
            pieces = ingest_document(raw, default_category=plan.document_category)
        except Exception as exc:  # noqa: BLE001 - 单篇入库失败不影响其它站点文章
            logger.warning("固定站点文章入库失败 %s：%s", raw.source_url, exc)
            errors.append(f"入库失败 {raw.source_url}: {exc}")
            calls.append(
                {
                    "tool": "web_fetch",
                    "url": raw.source_url,
                    "status": "ingest_error",
                    "error": str(exc),
                }
            )
            continue
        content_hash = sha256_text(clean_text(raw.content))
        document_id = _document_id_by_hash(content_hash)
        if document_id is not None:
            document_ids.append(document_id)
        if pieces is not None:
            ingested += 1
        calls.append(
            {
                "tool": "web_fetch",
                "url": raw.source_url,
                "status": "ingested" if pieces is not None else "duplicate",
                "document_id": document_id,
                "chunks": pieces,
                "site_fallback": True,
            }
        )

    unique_ids = sorted(set(document_ids))
    if not unique_ids:
        return [], ingested
    chunks = retrieve(
        question,
        top_k=top_k,
        min_score=0.0,
        document_ids=unique_ids,
    )
    calls.append(
        {
            "tool": "kb_refresh",
            "document_ids": unique_ids,
            "hits": len(chunks),
            "site_fallback": True,
        }
    )
    return chunks, ingested


def _fixed_site_fallback(
    question: str,
    plan: QueryPlan,
    *,
    top_k: int | None,
    calls: list[dict[str, Any]],
    errors: list[str],
) -> tuple[list[RetrievedChunk], int]:
    """通用搜索没有可用结果时，到中国新闻网、钛媒体按关键词查找。"""
    if not settings.fixed_site_fallback_enabled:
        calls.append({"tool": "fixed_site_search", "status": "disabled"})
        return [], 0
    if plan.category is QueryCategory.PRODUCT_PRICE:
        calls.append(
            {
                "tool": "fixed_site_search",
                "status": "skipped",
                "reason": "product_price_requires_fresh_search",
            }
        )
        return [], 0
    try:
        fixed = search_fixed_sites(question)
    except Exception as exc:  # noqa: BLE001 - 固定站点失败不能让聊天接口崩溃
        logger.exception("固定站点检索失败")
        errors.append(f"固定站点检索失败：{exc}")
        calls.append({"tool": "fixed_site_search", "status": "error", "error": str(exc)})
        return [], 0
    calls.extend(fixed.tool_calls)
    errors.extend(fixed.errors)
    if not fixed.documents:
        return [], 0
    try:
        return _ingest_fixed_site_documents(
            question,
            fixed.documents,
            plan,
            top_k=top_k,
            calls=calls,
            errors=errors,
        )
    except Exception as exc:  # noqa: BLE001 - 入库/回查失败保持无证据
        logger.exception("固定站点文章入库/回查失败")
        errors.append(f"固定站点文章入库失败：{exc}")
        return [], 0


def search_fixed_sites_and_ingest(
    question: str,
    *,
    plan: QueryPlan | None = None,
    top_k: int | None = None,
) -> SearchOutcome:
    """只走固定来源站点（中国新闻网、钛媒体）的检索入库，供订阅无新鲜候选时兜底。"""
    query = " ".join(question.split()).strip()
    if not query:
        return SearchOutcome(mode="none", errors=["查询不能为空"])
    if not settings.search_enabled or not settings.search_fetch_enabled:
        return SearchOutcome(
            mode="none",
            errors=["搜索功能已关闭"],
            tool_calls=[{"tool": "fixed_site_search", "status": "disabled"}],
        )
    try:
        plan = plan or classify_query(query)
    except ValueError as exc:
        return SearchOutcome(mode="none", errors=[str(exc)])
    calls: list[dict[str, Any]] = []
    errors: list[str] = []
    chunks, ingested = _fixed_site_fallback(
        query,
        plan,
        top_k=top_k,
        calls=calls,
        errors=errors,
    )
    return SearchOutcome(
        chunks=chunks,
        mode="web" if chunks else "none",
        category=plan.category.value,
        search_query=query,
        engines=plan.engines,
        platforms=plan.platforms,
        ingested_documents=ingested,
        errors=errors,
        tool_calls=calls,
    )


def search_and_ingest(
    question: str,
    *,
    plan: QueryPlan | None = None,
    top_k: int | None = None,
    max_pages: int | None = None,
    extra_queries: list[str] | None = None,
    quality_rank: bool = False,
    use_browser: bool = True,
) -> SearchOutcome:
    """执行“分类 → 搜索（百度→360→固定站点）→ 抓取 → 入库 → 新文档回查”。

    extra_queries 为可选的聚焦子查询：只增加搜索召回并合并去重，不额外
    消耗抓取名额；quality_rank=True 时在抓取前按文章形态与关键词相关性
    对结果重新排序（供订阅检索使用，普通聊天默认保持原顺序）。
    """
    query = " ".join(question.split()).strip()
    if not query:
        return SearchOutcome(mode="none", errors=["查询不能为空"])

    calls: list[dict[str, Any]] = []
    errors: list[str] = []
    error_plan = plan
    if not settings.search_enabled:
        calls.append({"tool": "web_search", "status": "disabled"})
        return SearchOutcome(
            mode="none",
            errors=["SEARCH_ENABLED=false"],
            tool_calls=calls,
        )

    if error_plan is None:
        try:
            error_plan = classify_query(query)
        except ValueError as exc:
            return SearchOutcome(mode="none", errors=[str(exc)], tool_calls=calls)
    plan = error_plan
    _append_search_calls(calls, query, plan)

    platforms = plan.platforms
    results: list[SearchResult] = []
    if platforms:
        try:
            ecommerce = search_ecommerce_platforms(
                plan.search_query,
                platforms=plan.platforms,
                engines=plan.engines,
            )
        except SearchNotConfigured as exc:
            calls.append(
                {
                    "tool": "ecommerce_search",
                    "query": plan.search_query,
                    "engines": list(plan.engines),
                    "platforms": list(platforms),
                    "status": "not_configured",
                    "error": str(exc),
                }
            )
            return SearchOutcome(
                mode="none",
                category=plan.category.value,
                search_query=plan.search_query,
                engines=plan.engines,
                platforms=platforms,
                errors=[str(exc)],
                tool_calls=calls,
            )
        except SearchError as exc:
            calls.append(
                {
                    "tool": "ecommerce_search",
                    "query": plan.search_query,
                    "engines": list(plan.engines),
                    "platforms": list(platforms),
                    "status": "error",
                    "error": str(exc),
                }
            )
            errors.append(str(exc))
        else:
            calls.extend(ecommerce.tool_calls)
            errors.extend(ecommerce.errors)
            results = ecommerce.results
            platforms = ecommerce.platforms

        if not results:
            generic_engines = available_engines("general")
            try:
                results = search_web(
                    query,
                    category="general",
                    engines=generic_engines,
                )
            except SearchNotConfigured as exc:
                calls.append(
                    {
                        "tool": "web_search",
                        "query": query,
                        "engines": list(generic_engines),
                        "platforms": list(platforms),
                        "status": "not_configured",
                        "fallback": True,
                        "error": str(exc),
                    }
                )
                return SearchOutcome(
                    mode="none",
                    category=plan.category.value,
                    search_query=plan.search_query,
                    engines=plan.engines,
                    platforms=platforms,
                    errors=[*errors, str(exc)],
                    tool_calls=calls,
                )
            except SearchError as exc:
                calls.append(
                    {
                        "tool": "web_search",
                        "query": query,
                        "engines": list(generic_engines),
                        "platforms": list(platforms),
                        "status": "error",
                        "fallback": True,
                        "error": str(exc),
                    }
                )
                errors.append(str(exc))
            else:
                calls.append(
                    {
                        "tool": "web_search",
                        "query": query,
                        "engines": list(generic_engines),
                        "platforms": list(platforms),
                        "status": "ok",
                        "results": len(results),
                        "fallback": True,
                    }
                )
    else:
        try:
            results = search_web(
                plan.search_query,
                category=plan.category.value,
                engines=plan.engines,
            )
        except SearchNotConfigured as exc:
            calls.append(
                {
                    "tool": "web_search",
                    "query": plan.search_query,
                    "engines": list(plan.engines),
                    "platforms": list(platforms),
                    "status": "not_configured",
                    "error": str(exc),
                }
            )
            return SearchOutcome(
                mode="none",
                category=plan.category.value,
                search_query=plan.search_query,
                engines=plan.engines,
                platforms=platforms,
                errors=[str(exc)],
                tool_calls=calls,
            )
        except SearchError as exc:
            calls.append(
                {
                    "tool": "web_search",
                    "query": plan.search_query,
                    "engines": list(plan.engines),
                    "platforms": list(platforms),
                    "status": "error",
                    "error": str(exc),
                }
            )
            errors.append(str(exc))
        else:
            calls.append(
                {
                    "tool": "web_search",
                    "query": plan.search_query,
                    "engines": list(plan.engines),
                    "platforms": list(platforms),
                    "status": "ok",
                    "results": len(results),
                }
            )
    if not results and not settings.search_fetch_enabled:
        return SearchOutcome(
            mode="none",
            category=plan.category.value,
            search_query=plan.search_query,
            engines=plan.engines,
            platforms=platforms,
            search_results=0,
            errors=errors,
            tool_calls=calls,
        )

    if not settings.search_fetch_enabled:
        calls.append({"tool": "web_fetch", "status": "disabled"})
        return SearchOutcome(
            mode="none",
            category=plan.category.value,
            search_query=plan.search_query,
            engines=plan.engines,
            platforms=platforms,
            search_results=len(results),
            errors=[*errors, "SEARCH_FETCH_ENABLED=false"],
            tool_calls=calls,
        )

    focused_extras = [
        item.strip()
        for item in (extra_queries or [])
        if item and item.strip() and item.strip() != query
    ][:2]
    if focused_extras:
        engines_for_extra = plan.engines or available_engines("general")
        seen_result_keys = {result_dedupe_key(item.url) for item in results}
        for extra in focused_extras:
            try:
                extra_results = search_web(
                    extra,
                    category="general",
                    engines=engines_for_extra,
                )
            except SearchNotConfigured as exc:
                calls.append(
                    {
                        "tool": "web_search",
                        "query": extra,
                        "engines": list(engines_for_extra),
                        "status": "not_configured",
                        "extra_query": True,
                        "error": str(exc),
                    }
                )
                errors.append(str(exc))
            except SearchError as exc:
                calls.append(
                    {
                        "tool": "web_search",
                        "query": extra,
                        "engines": list(engines_for_extra),
                        "status": "error",
                        "extra_query": True,
                        "error": str(exc),
                    }
                )
                errors.append(str(exc))
            else:
                added = 0
                for item in extra_results:
                    key = result_dedupe_key(item.url)
                    if not key or key in seen_result_keys:
                        continue
                    seen_result_keys.add(key)
                    results.append(item)
                    added += 1
                calls.append(
                    {
                        "tool": "web_search",
                        "query": extra,
                        "engines": list(engines_for_extra),
                        "status": "ok",
                        "extra_query": True,
                        "results": len(extra_results),
                        "added": added,
                    }
                )
    if quality_rank and results:
        results = rank_search_results(
            results,
            query,
            extra_queries=focused_extras,
            page_budget=(
                settings.search_fetch_max_pages
                if max_pages is None
                else max(0, max_pages)
            ),
        )

    chunks: list[RetrievedChunk] = []
    fetched = 0
    ingested = 0
    search_results = len(results)
    if results:
        try:
            chunks, fetched, ingested, search_results = _ingest_search_results(
                query,
                results,
                plan,
                top_k=top_k,
                max_pages=max_pages,
                calls=calls,
                errors=errors,
                use_browser=use_browser,
            )
        except Exception as exc:  # noqa: BLE001 - 编排失败不能让聊天接口崩溃
            logger.exception("搜索结果抓取/入库失败")
            errors.append(str(exc))
            chunks, fetched, ingested, search_results = [], 0, 0, len(results)

    if not chunks:
        # 通用搜索为空、全部引擎失败或抓取后没有可用片段：
        # 最后到固定来源站点（中国新闻网、钛媒体）按关键词查找并入库。
        fixed_chunks, fixed_ingested = _fixed_site_fallback(
            query,
            plan,
            top_k=top_k,
            calls=calls,
            errors=errors,
        )
        chunks = fixed_chunks
        ingested += fixed_ingested

    return SearchOutcome(
        chunks=chunks,
        mode="web" if chunks else "none",
        category=plan.category.value,
        search_query=plan.search_query,
        engines=plan.engines,
        platforms=platforms,
        search_results=search_results,
        fetched_pages=fetched,
        ingested_documents=ingested,
        errors=errors,
        tool_calls=calls,
    )


def retrieve_with_fallback(
    question: str,
    *,
    top_k: int | None = None,
) -> SearchOutcome:
    """按问题类型与知识库置信度决定直接回答还是重新联网检索。"""
    query = " ".join(question.split()).strip()
    if not query:
        return SearchOutcome(mode="none", errors=["查询不能为空"])

    try:
        preliminary_plan = classify_query(query)
    except ValueError as exc:
        return SearchOutcome(mode="none", errors=[str(exc)])

    if preliminary_plan.category is QueryCategory.PRODUCT_PRICE:
        chunks: list[RetrievedChunk] = []
        calls: list[dict[str, Any]] = [
            {
                "tool": "kb_search",
                "query": query,
                "hits": 0,
                "status": "skipped",
                "reason": "product_price_requires_fresh_search",
            }
        ]
    else:
        chunks = retrieve(query, top_k=top_k)
        calls = [{"tool": "kb_search", "query": query, "hits": len(chunks)}]
        if chunks and _kb_is_sufficient(preliminary_plan, chunks):
            return SearchOutcome(chunks=chunks, mode="kb", tool_calls=calls)
        if chunks:
            calls[0]["decision"] = "low_confidence_refresh"

    if not settings.search_enabled:
        calls.append({"tool": "web_search", "status": "disabled"})
        return SearchOutcome(
            mode="none",
            errors=["SEARCH_ENABLED=false"],
            tool_calls=calls,
        )

    web = search_and_ingest(query, top_k=top_k)
    web.tool_calls = calls + web.tool_calls
    return web


def index_new_document(
    *,
    url: str,
    title: str,
    content: str,
    source: str,
    publish_time=None,
    category: str | None = None,
) -> int | None:
    """手工/Agent 工具使用：把一篇内容加入知识库并返回文档 ID。"""
    raw = RawDocument(
        title=title,
        content=content,
        source=source,
        source_url=url,
        publish_time=publish_time,
        category=category,
    )
    ingest_document(raw, default_category=category)
    return _document_id_by_hash(sha256_text(clean_text(content)))
