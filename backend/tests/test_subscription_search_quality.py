from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.agent.query_router import QueryCategory, QueryPlan
from app.core.config import settings
from app.db import SessionLocal, init_db
from app.db.models import Chunk, Document
from app.rag import orchestrator
from app.rag.orchestrator import SearchOutcome
from app.rag.retriever import RetrievedChunk
from app.search.base import SearchResult
from app.search.quality import focused_queries, query_terms, rank_search_results
from app.search.service import available_engines
from app.skills.base import SkillContext
from app.skills.packages.subscription_search.scripts import adapter


def _new_doc(
    *,
    title: str,
    content: str,
    publish_time: datetime | None,
    source: str = "测试媒体",
) -> Document:
    return Document(
        source=source,
        source_url=f"https://example.com/{uuid.uuid4().hex}",
        title=title,
        content=content,
        publish_time=publish_time,
        category="商业资讯",
        content_hash=uuid.uuid4().hex,
        status="ACTIVE",
    )


def _add_chunk(db, doc: Document, index: int, content: str) -> Chunk:
    chunk = Chunk(
        document_id=doc.id,
        chunk_index=index,
        content=content,
        token_count=len(content),
        vector_id=f"test-{uuid.uuid4().hex}",
        chunk_metadata={},
    )
    db.add(chunk)
    return chunk


def test_focused_queries_and_terms_split_subject_and_facets() -> None:
    primary, extras = focused_queries("小米公司 最新新闻 动态 财报 产品发布")
    assert primary == "小米公司"
    assert extras == ["小米公司 财报 产品发布"]

    terms, subject_terms = query_terms("小米公司 最新新闻 动态 财报 产品发布")
    assert "小米" in terms and "财报" in terms
    assert subject_terms == ["小米"]


def test_rank_search_results_prefers_articles_over_homepages() -> None:
    homepage = SearchResult(
        title="新能源汽车行业首页",
        url="https://example.com/",
        snippet="新能源汽车 资讯 首页",
        engine="baidu",
        rank=1,
    )
    article = SearchResult(
        title="新能源汽车动力电池回收新规发布",
        url="https://news.example.com/2026/12/24/article-123.html",
        snippet="新能源汽车 电池回收 新规 明年实施",
        engine="baidu",
        rank=4,
    )
    ranked = rank_search_results(
        [homepage, article], "新能源汽车行业最新动态", page_budget=3
    )
    assert ranked[0].url == article.url


def test_subscription_search_collects_all_fetched_documents_and_full_chunks(
    monkeypatch,
) -> None:
    init_db()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        good = _new_doc(
            title="新能源汽车产业周报",
            content="新能源汽车 电池 回收 新规 将于下月实施。" * 8,
            publish_time=now - timedelta(days=1),
        )
        unknown_fresh = _new_doc(
            title="新能源汽车行业观察",
            content="新能源汽车 渠道 变化 分析。",
            publish_time=None,
        )
        stale = _new_doc(
            title="新能源汽车旧闻",
            content="新能源汽车 很早以前的新闻。",
            publish_time=now - timedelta(days=30),
        )
        db.add_all([good, unknown_fresh, stale])
        db.flush()
        # 这篇文档有很多切片；关键词在靠后的切片里，且它不在语义 Top-K 返回中。
        for index, text in enumerate(
            ["目录 导航 广告 说明", "相关车型列表展示", "无关的导语段落", "新能源汽车 电池 回收 新规 实施细则"]
        ):
            _add_chunk(db, good, index, text)
        _add_chunk(db, unknown_fresh, 0, "新能源汽车 渠道 变化 分析")
        _add_chunk(db, stale, 0, "新能源汽车 旧闻")
        good_id, unknown_id, stale_id = good.id, unknown_fresh.id, stale.id
        db.commit()

    captured = {}

    def fake_search(question, **kwargs):
        captured["question"] = question
        captured["kwargs"] = kwargs
        return SearchOutcome(
            # 语义 Top-K 只召回旧文；必须依赖本轮抓取的全部文档重新筛选。
            chunks=[
                RetrievedChunk(
                    chunk_id=999,
                    document_id=stale_id,
                    title="新能源汽车旧闻",
                    source="测试",
                    source_url="https://example.com/stale",
                    publish_time=(now - timedelta(days=30)).isoformat(),
                    content="旧闻",
                    score=0.99,
                )
            ],
            mode="web",
            search_results=10,
            ingested_documents=3,
            tool_calls=[
                {"tool": "web_fetch", "status": "ingested", "document_id": good_id},
                {"tool": "web_fetch", "status": "ingested", "document_id": unknown_id},
                {"tool": "web_fetch", "status": "ingested", "document_id": stale_id},
                {"tool": "kb_refresh", "document_ids": [good_id, unknown_id, stale_id]},
            ],
        )

    monkeypatch.setattr(adapter, "search_and_ingest", fake_search)
    result = adapter.run(
        {"query": "新能源汽车行业最新动态", "lookback_days": 7, "limit": 3},
        SkillContext(user_id=None),
    )

    assert captured["question"] == "新能源汽车行业"
    assert captured["kwargs"]["quality_rank"] is True
    assert captured["kwargs"]["use_browser"] is False
    assert result["count"] == 2
    assert set(result["document_ids"]) == {good_id, unknown_id}
    by_id = {item["document_id"]: item for item in result["results"]}
    assert by_id[good_id]["title"] == "新能源汽车产业周报"
    assert "实施细则" in by_id[good_id]["content"]
    assert by_id[unknown_id]["publish_time"] is None
    assert result["diagnostics"]["candidate_documents"] == 3
    assert result["diagnostics"]["stale_documents"] == 1
    assert result["diagnostics"]["selected_documents"] == 2
    assert result["diagnostics"]["fixed_site_fallback"] is False


def test_subscription_search_requires_subject_and_falls_back_to_fixed_sites(
    monkeypatch,
) -> None:
    init_db()
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        unrelated = _new_doc(
            title="某基金发布季度财报",
            content="该基金发布财报，产品发布节奏变化。" * 5,
            publish_time=now - timedelta(days=1),
        )
        fixed_doc = _new_doc(
            title="小米发布新车与季度财报",
            content="小米公司发布季度财报，并公布新产品。" * 5,
            publish_time=now - timedelta(days=1),
            source="中国新闻网（站内检索）",
        )
        db.add_all([unrelated, fixed_doc])
        db.flush()
        _add_chunk(db, unrelated, 0, "该基金发布财报，产品发布节奏变化。")
        _add_chunk(db, fixed_doc, 0, "小米公司发布季度财报，并公布新产品。")
        unrelated_id, fixed_id = unrelated.id, fixed_doc.id
        db.commit()

    fallback_calls = []

    def fake_search(question, **kwargs):
        return SearchOutcome(
            chunks=[],
            mode="web",
            search_results=4,
            ingested_documents=1,
            tool_calls=[
                {"tool": "web_fetch", "status": "ingested", "document_id": unrelated_id}
            ],
        )

    def fake_fixed(question, **kwargs):
        fallback_calls.append(question)
        return SearchOutcome(
            chunks=[],
            mode="web",
            ingested_documents=1,
            tool_calls=[
                {"tool": "web_fetch", "status": "ingested", "document_id": fixed_id}
            ],
        )

    monkeypatch.setattr(adapter, "search_and_ingest", fake_search)
    monkeypatch.setattr(adapter, "search_fixed_sites_and_ingest", fake_fixed)
    result = adapter.run(
        {"query": "小米公司 最新新闻 动态 财报 产品发布", "lookback_days": 30, "limit": 3},
        SkillContext(user_id=None),
    )

    assert fallback_calls == ["小米公司"]
    assert result["count"] == 1
    assert result["document_ids"] == [fixed_id]
    assert result["diagnostics"]["fixed_site_fallback"] is True
    assert result["diagnostics"]["irrelevant_documents"] == 1
    assert result["results"][0]["title"] == "小米发布新车与季度财报"


def test_orchestrator_merges_extra_query_results(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_enabled", True)
    monkeypatch.setattr(settings, "search_fetch_enabled", True)
    monkeypatch.setattr(settings, "fixed_site_fallback_enabled", False)
    monkeypatch.setattr(orchestrator, "_append_search_calls", orchestrator._append_search_calls)
    queries: list[str] = []

    def fake_search_web(query, **kwargs):
        queries.append(query)
        return []

    monkeypatch.setattr(orchestrator, "search_web", fake_search_web)
    plan = QueryPlan(
        category=QueryCategory.BUSINESS_NEWS,
        label="商业资讯",
        search_query="小米公司",
        engines=available_engines("business_news"),
        document_category="商业资讯",
    )
    outcome = orchestrator.search_and_ingest(
        "小米公司",
        plan=plan,
        extra_queries=["小米公司 财报 产品发布"],
        quality_rank=True,
        use_browser=False,
    )
    assert queries == ["小米公司", "小米公司 财报 产品发布"]
    extra_calls = [call for call in outcome.tool_calls if call.get("extra_query")]
    assert len(extra_calls) == 1
    assert extra_calls[0]["query"] == "小米公司 财报 产品发布"


def test_crawler_url_date_fallback(monkeypatch) -> None:
    from app.search.crawler import parse_html

    monkeypatch.setattr(settings, "search_fetch_min_chars", 30)
    html = """
    <html><head><title>无日期元数据的文章</title></head>
    <body><article><p>第一段正文用于测试 URL 日期兜底，内容长度足够通过阈值检查。</p>
    <p>第二段正文继续提供信息，页面没有 meta 发布时间也没有 time 标签。</p></article></body></html>
    """
    page = parse_html(html, "https://example.com/news/2026/12/24/article.html")
    assert page is not None
    assert page.publish_time == datetime(2026, 12, 24, 23, 59, 59)