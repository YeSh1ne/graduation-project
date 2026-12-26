from __future__ import annotations

import json
import uuid

import pytest

from app.agent.intent import detect_intent, is_product_service_query
from app.agent.runtime import run_agent
from app.db import SessionLocal, init_db
from app.db.models import User
from app.search.base import SearchResult
from app.search.crawler import FetchedPage
from app.search.platforms import EcommerceSearchOutcome
from app.services.llm_gateway import LLMCompletion, LLMGateway
from app.skills.base import SkillContext
from app.skills.packages.product_cs.scripts import adapter as product_adapter
from app.skills.registry import invoke_skill, list_skill_calls, register_configured_skills

CONTEXT = SkillContext(user_id=1, role="USER", trace_id="product-cs-test")


@pytest.fixture(autouse=True)
def configured_skills():
    init_db()
    register_configured_skills()


def _fake_evidence_search(query, **kwargs):
    if "评价" in query:
        return [
            SearchResult(
                title="美的 MB-FB40Simple101 使用评价与预约问题",
                url="https://reviews.example.com/mb-fb40",
                snippet="用户反馈：美的 MB-FB40Simple101 电饭煲预约时先按预约键，再用加减键选择时间。",
                source="使用评价",
                engine="so360",
                rank=1,
            )
        ]
    return [
        SearchResult(
            title="美的 MB-FB40Simple101 电饭煲说明书",
            url="https://manual.example.com/mb-fb40.html",
            snippet="美的 MB-FB40Simple101 电饭煲说明书：预约操作与清洗注意事项。",
            source="说明书站",
            engine="baidu",
            rank=1,
        )
    ]


def _fake_ecommerce(base, **kwargs):
    return EcommerceSearchOutcome(
        results=[
            SearchResult(
                title="美的 MB-FB40Simple101 电饭煲 京东自营",
                url="https://item.jd.com/100012345678.html",
                snippet="美的 MB-FB40Simple101 电饭煲，支持预约与多种烹饪模式。",
                source="京东",
                platform="jd",
            )
        ],
        platforms=("jd",),
    )


def _fake_fetch(url, **kwargs):
    if "manual.example.com" in url:
        return FetchedPage(
            url=url,
            title="美的 MB-FB40Simple101 电饭煲说明书",
            content=(
                "美的 MB-FB40Simple101 电饭煲预约操作：先按预约键，再按加减键选择预约时间，"
                "最后按开始键启动。清洗前必须拔掉电源并等待内胆冷却。"
            ),
            source="说明书站",
            publish_time=None,
        )
    return FetchedPage(
        url=url,
        title="美的 MB-FB40Simple101 电饭煲 京东自营",
        content="美的 MB-FB40Simple101 电饭煲商品详情，支持预约功能和多种烹饪模式。",
        source="京东",
        publish_time=None,
    )


def test_identity_extraction_and_need_more_info(monkeypatch) -> None:
    identity = product_adapter.extract_product_identity(
        "我买的美的 MB-FB40Simple101 电饭煲怎么预约定时？"
    )
    assert identity.brand == "美的"
    assert identity.category == "电饭煲"
    assert identity.model == "MB-FB40Simple101"

    url_identity = product_adapter.extract_product_identity(
        "https://item.jd.com/100012345678.html 这个怎么安装？"
    )
    assert url_identity.product_url == "https://item.jd.com/100012345678.html"
    assert url_identity.sku == "100012345678"

    def forbidden(*args, **kwargs):
        raise AssertionError("商品信息不足时不应发起网络搜索")

    monkeypatch.setattr(product_adapter, "search_web", forbidden)
    monkeypatch.setattr(product_adapter, "search_ecommerce_platforms", forbidden)
    outcome = invoke_skill("product_cs", {"query": "我买的破壁机怎么用"}, CONTEXT)
    assert outcome["status"] == "OK"
    result = outcome["result"]
    assert result["outcome"] == "NEED_MORE_INFO"
    assert result["results"] == []
    assert "型号" in result["message"]
    assert result["diagnostics"]["missing_fields"] == ["型号或商品链接"]


def test_product_cs_collects_public_evidence_without_ingesting(monkeypatch) -> None:
    monkeypatch.setattr(product_adapter, "search_web", _fake_evidence_search)
    monkeypatch.setattr(product_adapter, "search_ecommerce_platforms", _fake_ecommerce)
    monkeypatch.setattr(product_adapter, "fetch_page", _fake_fetch)
    monkeypatch.setattr(product_adapter, "fetch_rendered_page", lambda *args, **kwargs: None)

    outcome = invoke_skill(
        "product_cs",
        {"query": "我买的美的 MB-FB40Simple101 电饭煲怎么预约定时？", "limit": 3},
        CONTEXT,
    )
    assert outcome["status"] == "OK"
    result = outcome["result"]
    assert result["outcome"] == "EVIDENCE_FOUND"
    assert result["product"]["model"] == "MB-FB40Simple101"
    assert result["results"]
    assert any("预约" in item["content"] for item in result["results"])
    assert all(item["source_url"].startswith("https://") for item in result["results"])
    assert result["diagnostics"]["fetched_pages"] >= 1
    assert list_skill_calls("product_cs")[0]["status"] == "OK"


def test_product_cs_url_only_fetches_product_page(monkeypatch) -> None:
    seen_queries: list[str] = []

    def fake_search(query, **kwargs):
        seen_queries.append(query)
        return []

    jd_url = "https://item.jd.com/100012345678.html"
    monkeypatch.setattr(product_adapter, "search_web", fake_search)
    monkeypatch.setattr(
        product_adapter,
        "search_ecommerce_platforms",
        lambda *args, **kwargs: EcommerceSearchOutcome(platforms=("jd",)),
    )
    monkeypatch.setattr(product_adapter, "fetch_page", _fake_fetch)
    monkeypatch.setattr(product_adapter, "fetch_rendered_page", lambda *args, **kwargs: None)

    outcome = invoke_skill(
        "product_cs",
        {"query": f"{jd_url} 这个商品怎么安装？", "limit": 1, "use_browser": False},
        CONTEXT,
    )
    result = outcome["result"]
    assert result["outcome"] == "EVIDENCE_FOUND"
    assert result["product"]["sku"] == "100012345678"
    assert any("100012345678" in query for query in seen_queries)
    assert result["results"][0]["source_url"] == jd_url


def test_product_cs_refuses_when_no_evidence(monkeypatch) -> None:
    monkeypatch.setattr(product_adapter, "search_web", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        product_adapter,
        "search_ecommerce_platforms",
        lambda *args, **kwargs: EcommerceSearchOutcome(platforms=("jd",)),
    )
    monkeypatch.setattr(product_adapter, "fetch_page", lambda *args, **kwargs: None)
    monkeypatch.setattr(product_adapter, "fetch_rendered_page", lambda *args, **kwargs: None)

    outcome = invoke_skill(
        "product_cs",
        {"query": "美的 MB-FB40Simple101 电饭煲怎么用", "use_browser": False},
        CONTEXT,
    )
    result = outcome["result"]
    assert result["outcome"] == "INSUFFICIENT_EVIDENCE"
    assert result["results"] == []
    assert "无法回答" in result["message"]


def test_product_intent_routes_agent_to_product_cs(monkeypatch) -> None:
    query = "我买的美的 MB-FB40Simple101 电饭煲怎么预约定时？"
    assert is_product_service_query(query) is True
    assert detect_intent(query, skill_terms=[("product_cs", "商品客户服务")]) == "SKILL"

    with SessionLocal() as db:
        user = User(
            username=f"product_agent_{uuid.uuid4().hex[:8]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    calls: list[list[dict[str, str]]] = []
    responses = [
        json.dumps(
            {
                "action": "tool",
                "tool": "product_cs",
                "arguments": {"query": query, "limit": 2},
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {"action": "final_answer", "answer": "按预约键后选择时间即可。[1]"},
            ensure_ascii=False,
        ),
    ]

    def fake_llm(self, messages):
        calls.append(messages)
        return LLMCompletion(content=responses.pop(0), prompt_tokens=10, completion_tokens=5)

    monkeypatch.setattr(LLMGateway, "complete_chat", fake_llm)
    monkeypatch.setattr(product_adapter, "search_web", _fake_evidence_search)
    monkeypatch.setattr(product_adapter, "search_ecommerce_platforms", _fake_ecommerce)
    monkeypatch.setattr(product_adapter, "fetch_page", _fake_fetch)
    monkeypatch.setattr(product_adapter, "fetch_rendered_page", lambda *args, **kwargs: None)

    result = run_agent(query, user, trace_id="product-agent-trace")
    assert result["intent"] == "SKILL"
    assert result["status"] == "SUCCEEDED"
    assert len(calls) == 2
    step = result["state"]["steps"][0]
    assert step["tool"] == "product_cs"
    assert step["status"] == "OK"
    assert step["result_status"] == "OK"
    assert result["state"]["citations"]
    assert result["state"]["answer"] == "按预约键后选择时间即可。[1]"


def test_product_agent_guard_refuses_when_product_info_missing(monkeypatch) -> None:
    with SessionLocal() as db:
        user = User(
            username=f"product_guard_{uuid.uuid4().hex[:8]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    responses = [
        json.dumps(
            {
                "action": "tool",
                "tool": "product_cs",
                "arguments": {"query": "我买的破壁机怎么用"},
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {"action": "final_answer", "answer": "直接按启动键就可以。"},
            ensure_ascii=False,
        ),
    ]

    def fake_llm(self, messages):
        return LLMCompletion(content=responses.pop(0), prompt_tokens=10, completion_tokens=5)

    monkeypatch.setattr(LLMGateway, "complete_chat", fake_llm)
    result = run_agent("我买的破壁机怎么用", user)
    assert result["status"] == "SUCCEEDED"
    assert result["intent"] == "SKILL"
    assert "无法确认具体商品" in result["state"]["answer"]
    assert "直接按启动键" not in result["state"]["answer"]