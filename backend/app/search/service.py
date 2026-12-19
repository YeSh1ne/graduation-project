"""搜索服务：多引擎调度、结果合并与按链接去重。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from app.core.config import settings
from app.search.base import (
    SearchError,
    SearchNotConfigured,
    SearchProvider,
    SearchResult,
)
from app.search.crawl_search import CrawlSearchProvider

logger = logging.getLogger(__name__)

_COMMERCE_CATEGORIES = {"product_price", "product", "ecommerce"}


def _parse_engine_csv(raw: str) -> tuple[str, ...]:
    names: list[str] = []
    for part in raw.split(","):
        name = part.strip().lower()
        if name and name not in names:
            names.append(name)
    return tuple(names)


def available_engines(category: str = "") -> tuple[str, ...]:
    """按查询类别返回配置的引擎列表。"""
    raw = (
        settings.commerce_search_engines
        if category in _COMMERCE_CATEGORIES
        else settings.search_engines
    )
    return _parse_engine_csv(raw)


def get_search_provider() -> SearchProvider:
    """返回百度/360 搜索引擎爬虫，不使用搜索 API。"""
    name = (settings.search_provider or "crawl").strip().lower()
    if name in {"crawl", "crawler", "so360", "360", "baidu"}:
        return CrawlSearchProvider()
    raise SearchError(f"不支持的搜索提供方：{settings.search_provider}")


def result_dedupe_key(url: str) -> str:
    """跨搜索引擎的去重键：忽略协议、www、fragment 和末尾斜杠。"""
    value = url.strip()
    if not value:
        return ""
    if value.startswith("//"):
        value = f"https:{value}"
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return value
    host = parts.hostname or ""
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    query = f"?{parts.query}" if parts.query else ""
    return f"{host}{path}{query}"


def _resolve_engines(
    engines: Sequence[str] | str | None,
    category: str,
) -> tuple[str, ...]:
    if engines is None:
        return available_engines(category)
    if isinstance(engines, str):
        return _parse_engine_csv(engines)
    return _parse_engine_csv(",".join(str(item) for item in engines))


def search_web(
    query: str,
    *,
    category: str = "general",
    engines: Sequence[str] | str | None = None,
    per_engine: int | None = None,
    max_results: int | None = None,
    provider: SearchProvider | Any | None = None,
) -> list[SearchResult]:
    """执行通用搜索；同一链接只保留一次，跨引擎按名次交错合并。"""
    query = query.strip()
    if not query:
        return []

    names = _resolve_engines(engines, category)
    if not names:
        logger.warning("未配置任何搜索引擎")
        return []

    actual_provider = provider or get_search_provider()
    if getattr(actual_provider, "is_configured", True) is False:
        raise SearchNotConfigured(
            "当前搜索提供方未配置，请检查搜索相关配置"
        )

    per_engine = per_engine or settings.search_results_per_engine
    max_results = max_results or settings.search_max_results
    per_engine_results: list[list[SearchResult]] = []
    failures: list[str] = []
    successes = 0

    for name in names:
        try:
            rows = actual_provider.search(query, engine=name, limit=per_engine)
        except SearchNotConfigured:
            raise
        except SearchError as exc:
            failures.append(f"{name}：{exc}")
            logger.warning("搜索引擎 %s 失败：%s", name, exc)
            continue
        successes += 1
        if rows:
            per_engine_results.append(list(rows))

    if successes == 0 and failures:
        raise SearchError("；".join(failures))
    if not per_engine_results:
        return []

    combined: list[SearchResult] = []
    seen: set[str] = set()
    longest = max(len(rows) for rows in per_engine_results)
    for rank in range(longest):
        for rows in per_engine_results:
            if rank >= len(rows):
                continue
            item = rows[rank]
            key = result_dedupe_key(item.url)
            if not key or key in seen:
                continue
            seen.add(key)
            combined.append(item)
            if len(combined) >= max_results:
                return combined
    return combined


def _main() -> None:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="通用搜索调试")
    parser.add_argument("query")
    parser.add_argument("--category", default="general")
    parser.add_argument(
        "--engines",
        default=None,
        help="逗号分隔的搜索引擎：baidu,so360",
    )
    parser.add_argument("--per-engine", type=int, default=None)
    args = parser.parse_args()

    results = search_web(
        args.query,
        category=args.category,
        engines=args.engines,
        per_engine=args.per_engine,
    )
    print(json.dumps([item.to_dict() for item in results], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()
