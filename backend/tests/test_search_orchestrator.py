from __future__ import annotations

from app.core.config import settings
from app.rag import orchestrator
from app.rag.fixed_sites import FixedSiteOutcome
from app.rag.ingest import RawDocument
from app.rag.orchestrator import (
    SearchOutcome,
    retrieve_with_fallback,
    search_and_ingest,
)
from app.rag.retriever import RetrievedChunk
from app.search.base import SearchError, SearchNotConfigured, SearchResult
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


def _fixed_document() -> RawDocument:
    return RawDocument(
        title="人工智能企业完成新一轮融资",
        content="人工智能企业宣布完成新一轮融资，资金用于大模型研发。" * 8,
        source="中国新闻网（站内检索）",
        source_url="https://www.chinanews.com.cn/cj/2026/12-20/200001.shtml",
    )


def _fixed_outcome(document: RawDocument | None = None) -> FixedSiteOutcome:
    documents = [document or _fixed_document()]
    return FixedSiteOutcome(
        documents=documents,
        tool_calls=[
            {
                "tool": "fixed_site_search",
                "source": "中国新闻网",
                "status": "ok",
                "documents": 1,
            },
            {
                "tool": "fixed_site_search",
                "source": "钛媒体",
                "status": "empty",
                "documents": 0,
            },
        ],
    )


def _patch_fixed_ingest(monkeypatch) -> dict:
    captured: dict = {"retrieve": []}

    def fake_ingest(raw, *, default_category=None):
        captured["raw"] = raw
        captured["category"] = default_category
        return 2

    def fake_retrieve(question, top_k=None, *, min_score=None, document_ids=None):
        captured["retrieve"].append(
            {
                "question": question,
                "top_k": top_k,
                "min_score": min_score,
                "document_ids": list(document_ids or []),
            }
        )
        return [_chunk(document_id=88)]

    monkeypatch.setattr(orchestrator, "_document_id_by_url", lambda url: None)
    monkeypatch.setattr(orchestrator, "ingest_document", fake_ingest)
    monkeypatch.setattr(orchestrator, "_document_id_by_hash", lambda content_hash: 88)
    monkeypatch.setattr(orchestrator, "retrieve", fake_retrieve)
    return captured


def test_search_and_ingest_falls_back_to_fixed_sites_when_search_empty(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", True)
    fixed_queries: list[str] = []
    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        orchestrator,
        "search_fixed_sites",
        lambda query: (fixed_queries.append(query) or _fixed_outcome()),
    )
    captured = _patch_fixed_ingest(monkeypatch)

    outcome = search_and_ingest("最近人工智能融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert fixed_queries == ["最近人工智能融资新闻"]
    assert outcome.chunks[0].document_id == 88
    assert outcome.ingested_documents == 1
    assert outcome.search_results == 0
    assert captured["raw"].source == "中国新闻网（站内检索）"
    assert captured["category"] == "商业资讯"
    assert captured["retrieve"] == [
        {
            "question": "最近人工智能融资新闻",
            "top_k": None,
            "min_score": 0.0,
            "document_ids": [88],
        }
    ]
    tools = [call["tool"] for call in outcome.tool_calls]
    assert tools == [
        "query_router",
        "web_search",
        "fixed_site_search",
        "fixed_site_search",
        "web_fetch",
        "kb_refresh",
    ]


def test_search_and_ingest_falls_back_to_fixed_sites_when_all_engines_fail(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", True)

    def failing_search(*args, **kwargs):
        raise SearchError("baidu：触发安全验证；so360：访问异常")

    monkeypatch.setattr(orchestrator, "search_web", failing_search)
    monkeypatch.setattr(
        orchestrator, "search_fixed_sites", lambda query: _fixed_outcome()
    )
    _patch_fixed_ingest(monkeypatch)

    outcome = search_and_ingest("最近人工智能融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.chunks[0].document_id == 88
    web_search_call = next(
        call
        for call in outcome.tool_calls
        if call["tool"] == "web_search"
    )
    assert web_search_call["status"] == "error"
    assert "触发安全验证" in web_search_call["error"]
    assert any("触发安全验证" in error for error in outcome.errors)
    assert any(call["tool"] == "fixed_site_search" for call in outcome.tool_calls)


def test_search_and_ingest_falls_back_to_fixed_sites_when_results_unusable(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "search_snippet_fallback", False)
    monkeypatch.setattr(settings, "search_fetch_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", True)
    result = SearchResult(
        title="无法抓取的网页",
        url="https://example.com/unreachable",
        engine="baidu",
        rank=1,
    )
    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [result])
    def failing_fetch(url):
        raise RuntimeError("抓取失败")

    monkeypatch.setattr(orchestrator, "fetch_page", failing_fetch)
    monkeypatch.setattr(
        orchestrator, "search_fixed_sites", lambda query: _fixed_outcome()
    )
    _patch_fixed_ingest(monkeypatch)

    outcome = search_and_ingest("最近人工智能融资新闻", max_pages=1)

    assert outcome.mode == "web"
    assert outcome.chunks[0].document_id == 88
    statuses = [
        call.get("status")
        for call in outcome.tool_calls
        if call["tool"] == "web_fetch"
    ]
    assert statuses == ["error", "ingested"]
    assert any(
        call.get("url") == result.url and call.get("status") == "error"
        for call in outcome.tool_calls
        if call["tool"] == "web_fetch"
    )
    assert any("抓取失败" in error for error in outcome.errors)
    assert any(
        call.get("site_fallback") is True and call.get("status") == "ingested"
        for call in outcome.tool_calls
        if call["tool"] == "web_fetch"
    )


def test_search_and_ingest_skips_fixed_sites_when_fallback_disabled(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", False)
    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [])

    def should_not_search_fixed(query):
        raise AssertionError("关闭固定站点降级时不应访问中国新闻网/钛媒体")

    monkeypatch.setattr(orchestrator, "search_fixed_sites", should_not_search_fixed)

    outcome = search_and_ingest("最近人工智能融资新闻", max_pages=1)

    assert outcome.mode == "none"
    assert outcome.tool_calls[-1] == {
        "tool": "fixed_site_search",
        "status": "disabled",
    }


def test_search_and_ingest_product_query_does_not_use_fixed_sites(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", True)
    monkeypatch.setattr(
        orchestrator,
        "search_ecommerce_platforms",
        lambda *args, **kwargs: EcommerceSearchOutcome(
            results=[],
            platforms=("jd",),
            tool_calls=[{"tool": "ecommerce_search", "status": "empty"}],
        ),
    )
    monkeypatch.setattr(orchestrator, "search_web", lambda *args, **kwargs: [])

    def should_not_search_fixed(query):
        raise AssertionError("商品/价格问题不应到新闻网固定站点找价格")

    monkeypatch.setattr(orchestrator, "search_fixed_sites", should_not_search_fixed)

    outcome = search_and_ingest("京东 iPhone 17 价格", max_pages=1)

    assert outcome.mode == "none"
    assert outcome.chunks == []
    assert outcome.tool_calls[-1] == {
        "tool": "fixed_site_search",
        "status": "skipped",
        "reason": "product_price_requires_fresh_search",
    }


def test_retrieve_with_fallback_does_not_reuse_low_confidence_kb(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "rag_kb_strong_score", 0.66)
    monkeypatch.setattr(
        orchestrator, "retrieve", lambda *args, **kwargs: [_chunk(score=0.58)]
    )
    fake = SearchOutcome(
        mode="none",
        tool_calls=[{"tool": "web_search", "status": "ok", "results": 0}],
    )
    monkeypatch.setattr(orchestrator, "search_and_ingest", lambda *args, **kwargs: fake)

    outcome = retrieve_with_fallback("测试问题", top_k=5)

    assert outcome.mode == "none"
    assert outcome.chunks == []
    assert all(call["tool"] != "kb_fallback" for call in outcome.tool_calls)
