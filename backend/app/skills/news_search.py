"""商业资讯搜索 Skill：复用纯百度/360 爬虫及可选抓取入库链路。"""

from __future__ import annotations

from typing import Any

from app.rag.orchestrator import search_and_ingest
from app.search.service import search_web
from app.skills.base import SkillContext


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    query = arguments["query"].strip()
    limit = int(arguments.get("limit", 5))
    ingest = bool(arguments.get("ingest", False))
    if ingest:
        outcome = search_and_ingest(query, max_pages=min(limit, 3))
        return {
            "query": query,
            "mode": outcome.mode,
            "count": len(outcome.chunks),
            "results": [chunk.to_dict() for chunk in outcome.chunks],
            "search_results": outcome.search_results,
            "ingested_documents": outcome.ingested_documents,
            "errors": outcome.errors,
        }

    results = search_web(
        query,
        category="business_news",
        per_engine=limit,
        max_results=limit,
    )
    return {
        "query": query,
        "mode": "search",
        "count": len(results),
        "results": [item.to_dict() for item in results],
        "search_results": len(results),
        "ingested_documents": 0,
        "errors": [],
    }
