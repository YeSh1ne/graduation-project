from __future__ import annotations

from app.core.config import settings
from app.rag import orchestrator
from app.rag.orchestrator import (
    SearchOutcome,
    retrieve_with_fallback,
    search_and_ingest,
)
from app.rag.retriever import RetrievedChunk
from app.search.base import SearchNotConfigured, SearchResult
from app.search.crawler import FetchedPage
from app.search.platforms import EcommerceSearchOutcome


def _chunk(document_id: int = 10, score: float = 0.9) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=1,
        document_id=document_id,
        title="测试文章",
        source="测试来源",
        source_url="https://example.com/article",
        publish_time=None,
        content="测试正文",
        score=score,
    )


def test_retrieve_with_fallback_returns_kb_hits_without_search(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator, "retrieve", lambda *args, **kwargs: [_chunk()])
    called = False

    def fake_search(*args, **kwargs):
        nonlocal called
        called = True
        return SearchOutcome()

    monkeypatch.setattr(orchestrator, "search_and_ingest", fake_search)

    outcome = retrieve_with_fallback("测试问题", top_k=5)

    assert outcome.mode == "kb"
    assert outcome.chunks[0].document_id == 10
    assert called is False
    assert outcome.tool_calls[0]["tool"] == "kb_search"


def test_retrieve_with_fallback_prepends_kb_tool_call(monkeypatch) -> None:
    monkeypatch.setattr(orchestrator, "retrieve", lambda *args, **kwargs: [])
    fake = SearchOutcome(
        mode="none",
        tool_calls=[{"tool": "web_search", "status": "not_configured"}],
        errors=["未配置"],
    )
    monkeypatch.setattr(orchestrator, "search_and_ingest", lambda *args, **kwargs: fake)

    outcome = retrieve_with_fallback("测试问题")

    assert outcome.mode == "none"
    assert [call["tool"] for call in outcome.tool_calls] == ["kb_search", "web_search"]


def test_retrieve_with_fallback_searches_when_kb_confidence_is_low(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rag_kb_strong_score", 0.66)
    monkeypatch.setattr(
        orchestrator, "retrieve", lambda *args, **kwargs: [_chunk(score=0.58)]
    )
    fake = SearchOutcome(
        mode="none",
        tool_calls=[{"tool": "web_search", "status": "ok"}],
    )
    monkeypatch.setattr(orchestrator, "search_and_ingest", lambda *args, **kwargs: fake)

    outcome = retrieve_with_fallback("测试问题", top_k=5)

    assert outcome.mode == "none"
    assert outcome.tool_calls[0]["tool"] == "kb_search"
    assert outcome.tool_calls[0]["decision"] == "low_confidence_refresh"
    assert outcome.tool_calls[1]["tool"] == "web_search"


def test_retrieve_with_fallback_skips_kb_for_product_queries(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    def should_not_retrieve(*args, **kwargs):
        raise AssertionError("商品问题不应先用知识库直接回答")

    monkeypatch.setattr(orchestrator, "retrieve", should_not_retrieve)
    called = []

    def fake_search(question, top_k=None):
        called.append(question)
        return SearchOutcome(
            mode="web",
            platforms=("taobao",),
            tool_calls=[{"tool": "ecommerce_search", "status": "ok"}],
        )

    monkeypatch.setattr(orchestrator, "search_and_ingest", fake_search)

    outcome = retrieve_with_fallback("淘宝目前什么东西比较好卖？")

    assert outcome.mode == "web"
    assert called == ["淘宝目前什么东西比较好卖？"]
    assert outcome.tool_calls[0]["tool"] == "kb_search"
    assert outcome.tool_calls[0]["status"] == "skipped"
    assert outcome.tool_calls[1]["tool"] == "ecommerce_search"


def test_search_and_ingest_records_unconfigured_provider(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)

    def not_configured(*args, **kwargs):
        raise SearchNotConfigured("搜索提供方未配置")

    monkeypatch.setattr(orchestrator, "search_web", not_configured)

    outcome = search_and_ingest("最近人工智能融资新闻")

    assert outcome.mode == "none"
    assert outcome.tool_calls[0]["tool"] == "query_router"
    assert outcome.tool_calls[-1]["status"] == "not_configured"
    assert any("搜索提供方未配置" in error for error in outcome.errors)


def test_search_and_ingest_fetches_ingests_and_rechecks_new_documents(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)

    def fake_search(*args, **kwargs):
        return [
            SearchResult(
                title="搜索结果标题",
                url="https://example.com/news",
                engine="google",
                rank=1,
                source="Example",
            )
        ]

    page = FetchedPage(
        url="https://example.com/news",
        title="网页标题",
        content="正文内容" * 100,
        source="Example",
        publish_time=None,
        raw_html="<html></html>",
    )
    retrieve_calls = []

    def fake_retrieve(question, top_k=None, *, min_score=None, document_ids=None):
        retrieve_calls.append(
            {
                "question": question,
                "top_k": top_k,
                "min_score": min_score,
                "document_ids": list(document_ids or []),
            }
        )
        return [_chunk(document_id=42)]

    monkeypatch.setattr(orchestrator, "search_web", fake_search)
    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: None)
    monkeypatch.setattr(orchestrator, "fetch_page", lambda url: page)
    monkeypatch.setattr(orchestrator, "save_snapshot", lambda *args, **kwargs: "snapshot.html")
    monkeypatch.setattr(
        orchestrator,
        "ingest_document",
        lambda raw, *, default_category=None: 3,
    )
    monkeypatch.setattr(orchestrator, "_document_id_by_hash", lambda content_hash: 42)
    monkeypatch.setattr(orchestrator, "retrieve", fake_retrieve)

    outcome = search_and_ingest("最近融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.search_results == 1
    assert outcome.fetched_pages == 1
    assert outcome.ingested_documents == 1
    assert [chunk.document_id for chunk in outcome.chunks] == [42]
    assert retrieve_calls == [
        {
            "question": "最近融资新闻",
            "top_k": None,
            "min_score": 0.0,
            "document_ids": [42],
        }
    ]
    assert [call["tool"] for call in outcome.tool_calls] == [
        "query_router",
        "web_search",
        "web_fetch",
        "kb_refresh",
    ]


def test_search_and_ingest_uses_search_snippet_when_fetch_fails(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "search_snippet_fallback", True)
    monkeypatch.setattr(settings, "search_snippet_min_chars", 10)

    result = SearchResult(
        title="京东商品",
        url="https://item.jd.com/100209296355.html",
        snippet="京东JD.COM提供苹果iPhone 17正品行货，商品参数和购物指南。",
        engine="so360",
        rank=1,
        source="item.jd.com",
        platform="jd",
        published_hint="3天前",
    )
    captured = []

    def fake_ingest(raw, *, default_category=None):
        captured.append(raw)
        return 1

    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [result])
    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: None)
    monkeypatch.setattr(orchestrator, "fetch_page", lambda url: None)
    monkeypatch.setattr(orchestrator, "ingest_document", fake_ingest)
    monkeypatch.setattr(orchestrator, "_document_id_by_hash", lambda content_hash: 21)
    monkeypatch.setattr(
        orchestrator,
        "retrieve",
        lambda question, top_k=None, *, min_score=None, document_ids=None: [
            _chunk(document_id=21)
        ],
    )

    outcome = search_and_ingest("最近融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.ingested_documents == 1
    assert outcome.chunks[0].document_id == 21
    assert captured[0].content == result.snippet
    assert captured[0].source == "item.jd.com（搜索摘要）"
    assert captured[0].publish_time is not None
    assert any(
        call.get("status") == "snippet_ingested" for call in outcome.tool_calls
    )


def test_search_and_ingest_uses_browser_renderer_when_http_fetch_fails(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "search_browser_enabled", True)
    monkeypatch.setattr(settings, "search_browser_max_pages", 1)
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "search_snippet_fallback", False)

    result = SearchResult(
        title="京东商品",
        url="https://item.m.jd.com/product/100278222276.html",
        snippet="京东 iPhone 17 商品摘要",
        engine="so360",
        rank=1,
        source="item.m.jd.com",
        platform="jd",
    )
    page = FetchedPage(
        url=result.url,
        title="京东商品详情",
        content="商品正文" * 100,
        source="item.m.jd.com",
        publish_time=None,
        raw_html="<html><body>" + "商品正文" * 100 + "</body></html>",
    )
    captured = []
    rendered_urls = []

    def fake_ingest(raw, *, default_category=None):
        captured.append(raw)
        return 2

    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [result])
    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: None)
    monkeypatch.setattr(orchestrator, "fetch_page", lambda url: None)
    monkeypatch.setattr(
        orchestrator,
        "fetch_rendered_page",
        lambda url: (rendered_urls.append(url) or page),
    )
    monkeypatch.setattr(
        orchestrator, "save_snapshot", lambda *args, **kwargs: "snapshot.html"
    )
    monkeypatch.setattr(orchestrator, "ingest_document", fake_ingest)
    monkeypatch.setattr(orchestrator, "_document_id_by_hash", lambda content_hash: 31)
    monkeypatch.setattr(
        orchestrator,
        "retrieve",
        lambda question, top_k=None, *, min_score=None, document_ids=None: [
            _chunk(document_id=31)
        ],
    )

    outcome = search_and_ingest("最近融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.ingested_documents == 1
    assert rendered_urls == [result.url]
    assert captured[0].content == page.content
    assert not any(
        call.get("status") == "browser_empty" for call in outcome.tool_calls
    )
    rendered_calls = [
        call for call in outcome.tool_calls if call.get("renderer") == "browser"
    ]
    assert rendered_calls and rendered_calls[0]["status"] == "ingested"


def test_search_and_ingest_reuses_existing_document_without_fetching(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)

    def fake_search(*args, **kwargs):
        return [
            SearchResult(
                title="已有文章",
                url="https://example.com/existing",
                engine="baidu",
                rank=1,
            )
        ]

    monkeypatch.setattr(orchestrator, "search_web", fake_search)
    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: 7)
    monkeypatch.setattr(
        orchestrator,
        "fetch_page",
        lambda url: (_ for _ in ()).throw(AssertionError("不应重新抓取已有链接")),
    )
    monkeypatch.setattr(
        orchestrator,
        "retrieve",
        lambda question, top_k=None, *, min_score=None, document_ids=None: [
            _chunk(document_id=7)
        ],
    )

    outcome = search_and_ingest("查询已有资料", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.fetched_pages == 0
    assert outcome.ingested_documents == 0
    assert [call["status"] for call in outcome.tool_calls if call["tool"] == "web_fetch"] == [
        "reused"
    ]


def test_search_and_ingest_routes_product_queries_to_platforms(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")
    monkeypatch.setattr(settings, "commerce_search_engines", "so360")

    ecommerce_calls = []
    platform_result = SearchResult(
        title="京东商品",
        url="https://item.jd.com/100209296355.html",
        engine="so360",
        rank=1,
        platform="jd",
    )

    def fake_ecommerce(question, *, platforms=None, engines=None):
        ecommerce_calls.append((question, platforms, engines))
        return EcommerceSearchOutcome(
            results=[platform_result],
            platforms=("jd",),
            tool_calls=[
                {
                    "tool": "ecommerce_search",
                    "platform": "jd",
                    "label": "京东",
                    "status": "ok",
                    "results": 1,
                }
            ],
        )

    page = FetchedPage(
        url=platform_result.url,
        title="京东商品详情",
        content="商品正文" * 100,
        source="item.jd.com",
        publish_time=None,
        raw_html="<html></html>",
    )
    monkeypatch.setattr(orchestrator, "search_ecommerce_platforms", fake_ecommerce)
    monkeypatch.setattr(
        orchestrator,
        "search_web",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("商品查询不应再走通用搜索")
        ),
    )
    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: None)
    monkeypatch.setattr(orchestrator, "fetch_page", lambda url: page)
    monkeypatch.setattr(orchestrator, "save_snapshot", lambda *args, **kwargs: "snapshot.html")
    monkeypatch.setattr(
        orchestrator,
        "ingest_document",
        lambda raw, *, default_category=None: 2,
    )
    monkeypatch.setattr(orchestrator, "_document_id_by_hash", lambda content_hash: 11)
    monkeypatch.setattr(
        orchestrator,
        "retrieve",
        lambda question, top_k=None, *, min_score=None, document_ids=None: [
            _chunk(document_id=11)
        ],
    )

    outcome = search_and_ingest("京东 iPhone 17 价格", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.platforms == ("jd",)
    assert ecommerce_calls[0][1] == ("jd",)
    assert [call["tool"] for call in outcome.tool_calls] == [
        "query_router",
        "ecommerce_search",
        "web_fetch",
        "kb_refresh",
    ]
    assert outcome.tool_calls[0]["platforms"] == ["jd"]


def test_search_and_ingest_falls_back_to_general_search_when_platform_is_empty(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", False)
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")
    monkeypatch.setattr(settings, "commerce_search_engines", "so360")
    monkeypatch.setattr(settings, "search_engines", "so360")
    captured = []

    def fake_ecommerce(question, *, platforms=None, engines=None):
        return EcommerceSearchOutcome(
            results=[],
            platforms=("taobao",),
            tool_calls=[
                {
                    "tool": "ecommerce_search",
                    "platform": "taobao",
                    "status": "empty",
                }
            ],
        )

    def fake_generic(query, *, category="general", engines=None, **kwargs):
        captured.append({"query": query, "category": category, "engines": engines})
        return [
            SearchResult(
                title="淘宝选品经验",
                url="https://example.com/ranking",
                engine="so360",
                rank=1,
            )
        ]

    monkeypatch.setattr(orchestrator, "search_ecommerce_platforms", fake_ecommerce)
    monkeypatch.setattr(orchestrator, "search_web", fake_generic)

    outcome = search_and_ingest("淘宝 iPhone 17 价格", max_pages=1)

    assert outcome.mode == "none"
    assert captured == [
        {"query": "淘宝 iPhone 17 价格", "category": "general", "engines": ("so360",)}
    ]
    assert [call["tool"] for call in outcome.tool_calls[:4]] == [
        "query_router",
        "ecommerce_search",
        "web_search",
        "web_fetch",
    ]
    assert outcome.tool_calls[2]["fallback"] is True
    assert outcome.tool_calls[2]["results"] == 1


def test_search_and_ingest_respects_disabled_flag(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", False)

    outcome = search_and_ingest("测试问题")

    assert outcome.mode == "none"
    assert "SEARCH_ENABLED=false" in outcome.errors
    assert outcome.tool_calls[0]["status"] == "disabled"
