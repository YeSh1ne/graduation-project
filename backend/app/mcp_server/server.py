"""FastMCP 工具定义。

每次 FastAPI 生命周期通过 `create_mcp_server()` 创建独立实例，避免
StreamableHTTP session manager 在测试/重载时被重复 run。请求必须带
`X-API-Key: <MCP_API_KEY>`（或 `Authorization: Bearer ...`）。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from mcp.server.fastmcp import FastMCP
from sqlalchemy import func, select

from app.agent.query_router import CATEGORY_LABELS, QueryCategory, classify_query
from app.core.config import settings
from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Chunk, Document
from app.mcp_server.audit import write_audit
from app.rag.orchestrator import search_and_ingest as run_search_and_ingest
from app.rag.retriever import retrieve
from app.search.base import SearchError, SearchNotConfigured
from app.search.service import search_web
from app.skills.base import SkillContext
from app.skills.registry import invoke_skill, is_mcp_callable, list_skills

logger = logging.getLogger(__name__)


def _elapsed(start: float) -> float:
    return round(time.perf_counter() - start, 3)


def kb_search(query: str, top_k: int = 5) -> dict[str, Any]:
    """检索本地知识库，返回去重后的来源片段与相关度分数。"""
    start = time.perf_counter()
    q = query.strip()
    if not q:
        return {"query": "", "count": 0, "results": [], "error": "query 不能为空"}
    limit = max(1, min(int(top_k), 20))
    chunks = retrieve(q, top_k=limit)
    result = {
        "query": q,
        "count": len(chunks),
        "results": [chunk.to_dict() for chunk in chunks],
    }
    write_audit("kb_search", {"query": q, "top_k": limit}, "ok", {"count": len(chunks), "elapsed": _elapsed(start)})
    return result


def skill_list() -> dict[str, Any]:
    """列出当前启用的业务 Skill 及其输入输出 Schema。"""
    start = time.perf_counter()
    # MCP 以 SERVICE 身份调用：不暴露 data_scope=self 或权限不被 SERVICE 覆盖的 Skill。
    items = [item for item in list_skills() if is_mcp_callable(item)]
    write_audit("skill_list", {}, "ok", {"count": len(items), "elapsed": _elapsed(start)})
    return {"count": len(items), "results": items}


def skill_invoke(
    skill_id: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按 skill_id 调用已注册 Skill；参数由该 Skill 的 JSON Schema 校验。"""
    start = time.perf_counter()
    try:
        result = invoke_skill(
            skill_id,
            arguments,
            SkillContext(user_id=None, role="SERVICE"),
        )
    except AppError as exc:
        write_audit(
            "skill_invoke",
            {"skill_id": skill_id, "arguments": arguments or {}},
            "error",
            {"error": exc.message, "elapsed": _elapsed(start)},
        )
        return {
            "skill_id": skill_id,
            "status": "TIMEOUT" if exc.status_code == 504 else "ERROR",
            "code": exc.code,
            "error": exc.message,
            "data": exc.data,
        }
    write_audit(
        "skill_invoke",
        {"skill_id": skill_id, "arguments": arguments or {}},
        "ok",
        {"latency_ms": result["latency_ms"], "elapsed": _elapsed(start)},
    )
    return result


def web_search(
    query: str,
    category: str = "auto",
    engines: str = "",
    limit: int = 5,
) -> dict[str, Any]:
    """调用百度/360 搜索引擎爬虫，只返回结果列表，不抓取正文、不入库。"""
    start = time.perf_counter()
    q = query.strip()
    if not q:
        return {"query": "", "count": 0, "results": [], "error": "query 不能为空"}

    category_key = category.strip().lower()
    if category_key in {"", "auto"}:
        plan = classify_query(q)
        search_query = plan.search_query
        category_key = plan.category.value
    else:
        try:
            category_key = QueryCategory(category_key).value
        except ValueError:
            labels = ", ".join(item.value for item in QueryCategory)
            return {"error": f"不支持的 category；可选：auto, {labels}", "results": []}
        search_query = q

    limit = max(1, min(int(limit), 10))
    engine_list = [item.strip().lower() for item in engines.split(",") if item.strip()]
    try:
        results = search_web(
            search_query,
            category=category_key,
            engines=engine_list or None,
            per_engine=limit,
            max_results=limit,
        )
    except (SearchNotConfigured, SearchError) as exc:
        write_audit("web_search", {"query": q, "category": category_key}, "error", {"error": str(exc)})
        return {
            "query": search_query,
            "category": category_key,
            "count": 0,
            "results": [],
            "error": str(exc),
        }

    payload = {
        "query": search_query,
        "category": category_key,
        "count": len(results),
        "results": [item.to_dict() for item in results],
    }
    write_audit("web_search", {"query": q, "category": category_key, "engines": engine_list, "limit": limit}, "ok", {"count": len(results), "elapsed": _elapsed(start)})
    return payload


def search_and_ingest(query: str, max_pages: int = 3) -> dict[str, Any]:
    """按查询分类执行搜索 → 抓取公开网页 → 清洗入库 → 新文档回查。"""
    start = time.perf_counter()
    q = query.strip()
    if not q:
        return {"query": "", "mode": "none", "results": [], "error": "query 不能为空"}
    page_limit = max(0, min(int(max_pages), 10))
    outcome = run_search_and_ingest(q, max_pages=page_limit)
    payload = {
        "query": q,
        "mode": outcome.mode,
        "category": outcome.category,
        "search_query": outcome.search_query,
        "engines": list(outcome.engines),
        "platforms": list(outcome.platforms),
        "search_results": outcome.search_results,
        "fetched_pages": outcome.fetched_pages,
        "ingested_documents": outcome.ingested_documents,
        "results": [chunk.to_dict() for chunk in outcome.chunks],
        "errors": outcome.errors,
        "tool_calls": outcome.tool_calls,
    }
    write_audit(
        "search_and_ingest",
        {"query": q, "max_pages": page_limit},
        "ok" if not outcome.errors else "partial",
        {
            "mode": outcome.mode,
            "ingested_documents": outcome.ingested_documents,
            "fetched_pages": outcome.fetched_pages,
            "elapsed": _elapsed(start),
        },
    )
    return payload


def kb_stats() -> dict[str, Any]:
    """返回知识库文档、切片与分类统计。"""
    start = time.perf_counter()
    with SessionLocal() as db:
        document_count = int(db.scalar(select(func.count(Document.id))) or 0)
        chunk_count = int(db.scalar(select(func.count(Chunk.id))) or 0)
        category_rows = db.execute(
            select(Document.category, func.count(Document.id)).group_by(Document.category)
        ).all()
    categories = {
        (category or "未分类"): int(count) for category, count in category_rows
    }
    payload = {
        "documents": document_count,
        "chunks": chunk_count,
        "collection": settings.rag_collection,
        "embedding_model": settings.embedding_model,
        "categories": categories,
    }
    write_audit("kb_stats", {}, "ok", {"elapsed": _elapsed(start)})
    return payload


def create_mcp_server() -> FastMCP:
    """创建一个新的 FastMCP 实例并注册工具。"""
    server = FastMCP(
        "商业资讯知识库",
        instructions=(
            "商业资讯与客户服务知识库。优先使用 kb_search 查询已入库资料；"
            "知识库为空或结果不相关时，使用 web_search 获取公开网页线索，"
            "或使用 search_and_ingest 完成搜索、抓取和入库。"
            "通过 skill_list 查看业务 Skill，再用 skill_invoke 按清单调用。"
            "返回结果都包含来源链接，引用时应保留来源，不要编造未检索到的信息。"
        ),
        streamable_http_path="/mcp",
    )
    for tool in (kb_search, skill_list, skill_invoke, web_search, search_and_ingest, kb_stats):
        server.add_tool(tool)
    return server


__all__ = ["CATEGORY_LABELS", "create_mcp_server"]
