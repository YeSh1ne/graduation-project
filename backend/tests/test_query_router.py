from __future__ import annotations

import pytest

from app.agent.query_router import QueryCategory, classify_query, detect_category
from app.core.config import settings


def test_query_router_prioritizes_customer_service_intents() -> None:
    assert (
        detect_category("订单退款后物流怎么查最新消息")
        is QueryCategory.CUSTOMER_SERVICE
    )


def test_product_query_is_classified_and_augmented(monkeypatch) -> None:
    monkeypatch.setattr(settings, "commerce_search_engines", "baidu,google")
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    plan = classify_query("  iPhone 17   值得买吗？ ")

    assert plan.category is QueryCategory.PRODUCT_PRICE
    assert plan.search_query == "iPhone 17 值得买吗？ 价格 购买"
    assert plan.engines == ("baidu", "google")
    assert plan.document_category == "商品/电商"
    assert plan.platforms == ("jd", "taobao", "pdd")


def test_product_query_selects_mentioned_platforms(monkeypatch) -> None:
    monkeypatch.setattr(settings, "commerce_search_engines", "so360")
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    jd_plan = classify_query("京东 iPhone 17 价格")
    assert jd_plan.category is QueryCategory.PRODUCT_PRICE
    assert jd_plan.platforms == ("jd",)

    multi_plan = classify_query("淘宝和拼多多上的 iPhone 17 价格")
    assert multi_plan.platforms == ("taobao", "pdd")
    assert multi_plan.to_dict()["platforms"] == ["taobao", "pdd"]

    monkeypatch.setattr(settings, "ecommerce_enabled", False)
    assert classify_query("iPhone 17 价格").platforms == ()


def test_product_discovery_queries_are_not_rewritten(monkeypatch) -> None:
    monkeypatch.setattr(settings, "commerce_search_engines", "so360")
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    cases = [
        ("淘宝目前卖什么卖的比较好？", ()),
        ("拼多多目前什么东西比较好卖？", ()),
        ("京东目前什么东西比较好卖？", ()),
    ]
    for query, expected_platforms in cases:
        plan = classify_query(query)
        assert plan.category is QueryCategory.PRODUCT_PRICE
        assert plan.platforms == expected_platforms
        assert plan.search_query == query

    advisor = classify_query("智能手机哪个好用")
    assert advisor.category is QueryCategory.PRODUCT_PRICE
    assert advisor.search_query == "智能手机哪个好用"
    assert advisor.platforms == ()


def test_cheap_product_comparison_is_classified(monkeypatch) -> None:
    monkeypatch.setattr(settings, "commerce_search_engines", "so360")
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    plan = classify_query("淘宝和京东苹果手机最新版哪个便宜")
    assert plan.category is QueryCategory.PRODUCT_PRICE
    assert plan.platforms == ("jd", "taobao")


def test_company_query_without_hint_is_augmented(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_engines", "google,baidu")

    plan = classify_query("查一下比亚迪的股权结构")

    assert plan.category is QueryCategory.COMPANY_RESEARCH
    assert plan.search_query.endswith("公司 简介")
    assert plan.engines == ("google", "baidu")


def test_news_query_uses_general_search_engines(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_engines", "google,baidu")
    monkeypatch.setattr(settings, "commerce_search_engines", "baidu,google")

    plan = classify_query("最近人工智能融资新闻")

    assert plan.category is QueryCategory.BUSINESS_NEWS
    assert plan.engines == ("google", "baidu")


def test_classify_query_rejects_empty_text() -> None:
    with pytest.raises(ValueError):
        classify_query("   ")
