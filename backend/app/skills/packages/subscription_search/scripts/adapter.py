"""订阅增量检索：围绕订阅主题做聚焦搜索，从本轮全部入库文档中筛出新鲜且相关的增量证据。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from app.agent.query_router import QueryCategory, QueryPlan
from app.db import SessionLocal
from app.db.models import Chunk, Document
from app.rag.orchestrator import search_and_ingest, search_fixed_sites_and_ingest
from app.rag.retriever import RetrievedChunk
from app.search.dates import CN_TZ, parse_publish_time
from app.search.quality import focused_queries, query_terms
from app.search.service import available_engines
from app.skills.base import SkillContext

# 本轮新抓取入库但页面缺少发布时间的文档，允许以“首次发现”身份进入候选；
# 用较短的入库时间窗口避免把很久以前入库的无日期页面重新当成新闻。
RECENT_INGEST_WINDOW = timedelta(minutes=45)


def _as_utc(value: datetime | None, *, assume_tz: timezone = timezone.utc) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=assume_tz)
    return value.astimezone(timezone.utc)


def _doc_publish_time(doc: Document) -> datetime | None:
    raw = doc.publish_time
    if raw is None:
        return None
    if isinstance(raw, str):
        return parse_publish_time(raw)
    # SQLite 会丢失时区；网页发布时间按北京时间保存，无时区时按北京时间解释。
    return _as_utc(raw, assume_tz=CN_TZ)


def _candidate_document_ids(
    outcome: Any, excluded: set[int]
) -> tuple[list[int], int]:
    """从本轮工具调用和返回片段中收集全部候选文档 ID，而不只看语义 Top-K。"""
    all_ids: list[int] = []
    seen: set[int] = set()

    def add(value: Any) -> None:
        try:
            doc_id = int(value)
        except (TypeError, ValueError):
            return
        if doc_id <= 0 or doc_id in seen:
            return
        seen.add(doc_id)
        all_ids.append(doc_id)

    for call in getattr(outcome, "tool_calls", []) or []:
        if not isinstance(call, dict):
            continue
        if call.get("tool") not in {"web_fetch", "kb_refresh"}:
            continue
        add(call.get("document_id"))
        for item in call.get("document_ids", []) or []:
            add(item)
    for chunk in getattr(outcome, "chunks", []) or []:
        add(getattr(chunk, "document_id", None))
    excluded_count = sum(1 for doc_id in all_ids if doc_id in excluded)
    return [doc_id for doc_id in all_ids if doc_id not in excluded], excluded_count


def _load_db_documents(
    ids: list[int],
) -> tuple[dict[int, Document], dict[int, list[tuple[int, int, str]]]]:
    if not ids:
        return {}, {}
    with SessionLocal() as db:
        docs = {
            doc.id: doc
            for doc in db.scalars(select(Document).where(Document.id.in_(ids))).all()
        }
        rows = db.execute(
            select(Chunk.id, Chunk.document_id, Chunk.chunk_index, Chunk.content)
            .where(Chunk.document_id.in_(ids))
            .order_by(Chunk.document_id, Chunk.chunk_index)
        ).all()
    chunks_by_doc: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for chunk_id, document_id, chunk_index, content in rows:
        chunks_by_doc[document_id].append((chunk_id, chunk_index, content or ""))
    return docs, chunks_by_doc


def _compact_chunks(
    chunks: list[tuple[int, int, str]], keywords: list[str]
) -> tuple[int | None, str]:
    if not chunks:
        return None, ""
    ranked: list[tuple[int, int, int, str]] = []
    for chunk_id, chunk_index, content in chunks:
        folded = content.casefold()
        hits = sum(1 for keyword in keywords if keyword in folded)
        ranked.append((hits, chunk_index, chunk_id, content))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    top_chunk_id = ranked[0][2] if ranked else None
    picked = sorted(ranked[:3], key=lambda item: item[1])
    text = "\n".join(item[3].strip() for item in picked if item[3].strip())
    return top_chunk_id, text[:1600]


def _match_terms(
    title: str,
    full_text: str,
    keywords: list[str],
    subject_terms: list[str],
) -> tuple[list[str], list[str]]:
    if not keywords:
        return [], []
    folded_title = title.casefold()
    folded_all = full_text.casefold()
    matched = [keyword for keyword in keywords if keyword in folded_all]
    if not matched:
        return [], []
    if subject_terms and not any(term in matched for term in subject_terms):
        return [], []
    title_matched = [keyword for keyword in matched if keyword in folded_title]
    return matched, title_matched


def _freshness_score(
    published: datetime | None,
    *,
    now: datetime,
    lookback_days: int,
    recently_ingested: bool,
) -> float:
    if published is not None:
        age_days = max(0.0, (now - published).total_seconds()) / 86400
        return max(0.0, 1.0 - age_days / max(1, lookback_days))
    return 0.35 if recently_ingested else 0.0


def _select_candidates(
    outcome: Any,
    *,
    keywords: list[str],
    subject_terms: list[str],
    excluded: set[int],
    lookback_days: int,
    limit: int,
    now: datetime,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    candidate_ids, excluded_count = _candidate_document_ids(outcome, excluded)
    docs, chunks_by_doc = _load_db_documents(candidate_ids)
    fallback_chunks: dict[int, list[RetrievedChunk]] = defaultdict(list)
    for chunk in getattr(outcome, "chunks", []) or []:
        if getattr(chunk, "document_id", None) is not None:
            fallback_chunks[int(chunk.document_id)].append(chunk)

    cutoff = now - timedelta(days=lookback_days)
    stats = {
        "tool_candidates": len(candidate_ids) + excluded_count,
        "excluded_documents": excluded_count,
        "candidate_documents": 0,
        "stale_documents": 0,
        "unknown_time_documents": 0,
        "fresh_documents": 0,
        "irrelevant_documents": 0,
        "relevant_documents": 0,
        "selected_documents": 0,
    }
    relevant: list[dict[str, Any]] = []

    for doc_id in candidate_ids:
        doc = docs.get(doc_id)
        if doc is not None:
            title = (doc.title or "未命名资料").strip()
            full_text = f"{title}\n{doc.content or ''}"
            chunk_id, content = _compact_chunks(chunks_by_doc.get(doc_id, []), keywords)
            if not content:
                content = (doc.content or "").strip()[:1600]
            published = _doc_publish_time(doc)
            created_at = _as_utc(doc.created_at)
            recently_ingested = bool(
                created_at and created_at >= now - RECENT_INGEST_WINDOW
            )
            candidate = {
                "document_id": doc_id,
                "title": title,
                "source": doc.source or "未知来源",
                "source_url": doc.source_url,
                "publish_time": published.isoformat() if published else None,
                "published": published,
                "recently_ingested": recently_ingested,
                "content": content,
                "chunk_id": chunk_id,
                "full_text": full_text,
            }
        else:
            items = fallback_chunks.get(doc_id) or []
            if not items:
                continue
            first = items[0]
            title = (first.title or "未命名资料").strip()
            content = "\n".join(
                item.content.strip() for item in items if item.content and item.content.strip()
            )[:1600]
            full_text = f"{title}\n" + "\n".join(item.content or "" for item in items)
            published = None
            for item in items:
                published = parse_publish_time(item.publish_time)
                if published is not None:
                    break
            candidate = {
                "document_id": doc_id,
                "title": title,
                "source": first.source or "未知来源",
                "source_url": first.source_url,
                "publish_time": published.isoformat() if published else None,
                "published": published,
                "recently_ingested": False,
                "content": content,
                "chunk_id": first.chunk_id,
                "full_text": full_text,
            }

        stats["candidate_documents"] += 1
        published = candidate["published"]
        if published is not None:
            if published < cutoff:
                stats["stale_documents"] += 1
                continue
        elif not candidate["recently_ingested"]:
            stats["unknown_time_documents"] += 1
            continue
        stats["fresh_documents"] += 1

        matched, title_matched = _match_terms(
            candidate["title"],
            candidate["full_text"],
            keywords,
            subject_terms,
        )
        if not matched:
            stats["irrelevant_documents"] += 1
            continue
        stats["relevant_documents"] += 1
        freshness = _freshness_score(
            published,
            now=now,
            lookback_days=lookback_days,
            recently_ingested=candidate["recently_ingested"],
        )
        relevance = len(matched) + len(title_matched) * 1.5
        candidate["matched_terms"] = matched
        candidate["score"] = round(
            min(1.0, 0.4 + 0.1 * len(matched) + 0.2 * freshness), 3
        )
        candidate["rank_score"] = (
            relevance * 3 + freshness * 2 + (0.5 if published is not None else 0.0)
        )
        relevant.append(candidate)

    relevant.sort(key=lambda item: (-item["rank_score"], item["document_id"]))
    selected = relevant[: max(1, limit)]
    stats["selected_documents"] = len(selected)
    return selected, stats


def _merged_stats(base: dict[str, int], extra: dict[str, int]) -> dict[str, int]:
    merged = dict(base)
    for key in (
        "candidate_documents",
        "stale_documents",
        "unknown_time_documents",
        "fresh_documents",
        "irrelevant_documents",
        "relevant_documents",
    ):
        merged[key] = merged.get(key, 0) + extra.get(key, 0)
    return merged


def _to_chunk(item: dict[str, Any]) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=item["chunk_id"],
        document_id=item["document_id"],
        title=item["title"],
        source=item["source"],
        source_url=item["source_url"],
        publish_time=item["publish_time"],
        content=item["content"],
        score=float(item["score"]),
    )


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    query = arguments["query"].strip()
    limit = min(3, max(1, int(arguments.get("limit", 3))))
    excluded = {int(item) for item in arguments.get("exclude_document_ids", [])}
    try:
        lookback_days = int(arguments.get("lookback_days", 7))
    except (TypeError, ValueError):
        lookback_days = 7
    lookback_days = max(1, lookback_days)

    primary, extras = focused_queries(query)
    keywords, subject_terms = query_terms(query)
    plan = QueryPlan(
        category=QueryCategory.BUSINESS_NEWS,
        label="商业资讯",
        search_query=primary or query,
        engines=available_engines("business_news"),
        document_category="商业资讯",
        platforms=(),
    )
    outcome = search_and_ingest(
        primary or query,
        plan=plan,
        max_pages=limit,
        extra_queries=extras,
        quality_rank=True,
        use_browser=False,
    )
    now = datetime.now(timezone.utc)
    selected, stats = _select_candidates(
        outcome,
        keywords=keywords,
        subject_terms=subject_terms,
        excluded=excluded,
        lookback_days=lookback_days,
        limit=limit,
        now=now,
    )
    diagnostics: dict[str, Any] = {
        "query_used": primary or query,
        "extra_queries": extras,
        "fixed_site_fallback": False,
        **stats,
    }

    has_fixed_call = any(
        isinstance(call, dict) and call.get("tool") == "fixed_site_search"
        for call in getattr(outcome, "tool_calls", []) or []
    )
    if not selected and not has_fixed_call:
        # 通用搜索没有取得“新鲜且相关”的候选时，再到中国新闻网/钛媒体按主体词查找。
        diagnostics["fixed_site_fallback"] = True
        fixed_outcome = search_fixed_sites_and_ingest(primary or query, plan=plan)
        fixed_selected, fixed_stats = _select_candidates(
            fixed_outcome,
            keywords=keywords,
            subject_terms=subject_terms,
            excluded=excluded,
            lookback_days=lookback_days,
            limit=limit,
            now=now,
        )
        diagnostics = {
            **diagnostics,
            **_merged_stats(stats, fixed_stats),
            "fixed_site_fallback": True,
        }
        if fixed_selected:
            selected = fixed_selected
            diagnostics["selected_documents"] = len(selected)
            outcome.tool_calls = [
                *(getattr(outcome, "tool_calls", []) or []),
                *(getattr(fixed_outcome, "tool_calls", []) or []),
            ]
            outcome.errors = [
                *(getattr(outcome, "errors", []) or []),
                *(getattr(fixed_outcome, "errors", []) or []),
            ]
            outcome.ingested_documents = (
                getattr(outcome, "ingested_documents", 0)
                + getattr(fixed_outcome, "ingested_documents", 0)
            )
            outcome.search_results = (
                getattr(outcome, "search_results", 0)
                + getattr(fixed_outcome, "search_results", 0)
            )

    chunks = [_to_chunk(item) for item in selected]
    document_ids = [chunk.document_id for chunk in chunks if chunk.document_id is not None]
    return {
        "query": query,
        "mode": "web" if chunks else "none",
        "count": len(chunks),
        "results": [chunk.to_dict() for chunk in chunks],
        "document_ids": document_ids,
        "search_results": getattr(outcome, "search_results", 0),
        "ingested_documents": getattr(outcome, "ingested_documents", 0),
        "errors": list(getattr(outcome, "errors", []) or []),
        "diagnostics": diagnostics,
    }