"""订阅增量检索：复用搜索入库链路，并排除已经成功推送的文档。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.rag.orchestrator import search_and_ingest
from app.search.dates import parse_publish_time
from app.skills.base import SkillContext


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    query = arguments["query"].strip()
    limit = int(arguments.get("limit", 3))
    excluded = {int(item) for item in arguments.get("exclude_document_ids", [])}
    try:
        lookback_days = int(arguments.get("lookback_days", 7))
    except (TypeError, ValueError):
        lookback_days = 7
    lookback_days = max(1, lookback_days)

    outcome = search_and_ingest(query, max_pages=limit)
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    chunks = []
    for chunk in outcome.chunks:
        if chunk.document_id in excluded:
            continue
        published = parse_publish_time(chunk.publish_time)
        # 订阅日报只使用可确认发布时间且在时效窗口内的资料。
        if published is None or published < cutoff:
            continue
        chunks.append(chunk)
    document_ids = sorted(
        {chunk.document_id for chunk in chunks if chunk.document_id is not None}
    )
    return {
        "query": query,
        "mode": "web" if chunks else "none",
        "count": len(chunks),
        "results": [chunk.to_dict() for chunk in chunks],
        "document_ids": document_ids,
        "search_results": outcome.search_results,
        "ingested_documents": outcome.ingested_documents,
        "errors": outcome.errors,
    }
