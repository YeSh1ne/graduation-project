from __future__ import annotations

import pytest

from app.core.config import settings
from app.search import platforms as platform_search
from app.search.base import SearchNotConfigured, SearchResult
from app.search.platforms import (
    PLATFORM_PROFILES,
    search_ecommerce_platforms,
    select_platforms,
)


def _profile(key: str):
    return next(profile for profile in PLATFORM_PROFILES if profile.key == key)


def test_platform_profiles_accept_only_product_urls() -> None:
    jd = _profile("jd")
    taobao = _profile("taobao")
    pdd = _profile("pdd")

    assert jd.accepts_url("https://item.jd.com/100209296355.html?pcdk=abc")
    assert not jd.accepts_url("https://club.jd.com/comment/productPageComments.action?id=1")
    assert not jd.accepts_url("https://www.jd.com/")

    assert taobao.accepts_url("https://www.taobao.com/list/item/abc.htm")
    assert taobao.accepts_url("https://detail.tmall.com/item.htm?id=1")
    assert not taobao.accepts_url("https://bk.taobao.com/k/abc.htm")
    assert not taobao.accepts_url("https://www.taobao.com/")

    assert pdd.accepts_url("https://mobile.yangkeduo.com/goods.html?goods_id=1")
    assert not pdd.accepts_url("https://lp.pinduoduo.com/pc/abc")
    assert not pdd.accepts_url("https://mobile.yangkeduo.com/")


def test_select_platforms_defaults_and_aliases(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")

    assert select_platforms("iPhone 17 价格") == ("jd", "taobao", "pdd")
    assert select_platforms("在京东买 iPhone 17") == ("jd",)
    assert select_platforms("淘宝和拼多多上的 iPhone 17") == ("taobao", "pdd")
    assert select_platforms("天猫上的 iPhone 17") == ("taobao",)

    monkeypatch.setattr(settings, "ecommerce_enabled", False)
    assert select_platforms("京东 iPhone 17") == ()


def test_search_ecommerce_platforms_filters_and_interleaves(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd,taobao,pdd")
    monkeypatch.setattr(settings, "ecommerce_results_per_platform", 2)
    monkeypatch.setattr(settings, "ecommerce_max_results", 5)
    monkeypatch.setattr(settings, "ecommerce_query_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "search_results_per_engine", 5)

    calls = []

    def fake_search(query, **kwargs):
        calls.append((query, kwargs))
        if "site:jd.com" in query:
            return [
                SearchResult(title="京东商品", url="https://item.jd.com/1.html", engine="so360"),
                SearchResult(title="京东评价", url="https://club.jd.com/comment/1.html", engine="so360"),
            ]
        if "site:taobao.com" in query:
            return [
                SearchResult(title="淘宝商品1", url="https://www.taobao.com/list/item/1.htm", engine="so360"),
                SearchResult(title="淘宝百科", url="https://bk.taobao.com/k/1.htm", engine="so360"),
            ]
        if "site:tmall.com" in query:
            return [
                SearchResult(title="天猫商品", url="https://detail.tmall.com/item.htm?id=1", engine="so360"),
            ]
        if "site:yangkeduo.com" in query:
            return [
                SearchResult(title="拼多多首页", url="https://mobile.yangkeduo.com/", engine="so360"),
                SearchResult(title="拼多多广告", url="https://lp.pinduoduo.com/pc/abc", engine="so360"),
            ]
        return []

    monkeypatch.setattr(platform_search, "search_web", fake_search)

    outcome = search_ecommerce_platforms(
        "iPhone 17 价格",
        platforms=("jd", "taobao", "pdd"),
    )

    assert [query for query, _ in calls] == [
        "iPhone 17 价格 site:jd.com",
        "iPhone 17 价格 site:taobao.com",
        "iPhone 17 价格 site:tmall.com",
        "iPhone 17 价格 site:yangkeduo.com",
    ]
    assert all(kwargs["category"] == "product_price" for _, kwargs in calls)
    assert outcome.platforms == ("jd", "taobao", "pdd")
    assert [item.platform for item in outcome.results] == ["jd", "taobao", "taobao"]
    assert [item.title for item in outcome.results] == ["京东商品", "淘宝商品1", "天猫商品"]
    assert [call["platform"] for call in outcome.tool_calls] == ["jd", "taobao", "pdd"]
    assert [call["status"] for call in outcome.tool_calls] == ["ok", "ok", "empty"]
    assert [len(call["site_queries"]) for call in outcome.tool_calls] == [1, 2, 1]
    assert outcome.errors == []


def test_search_ecommerce_platforms_propagates_not_configured(monkeypatch) -> None:
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd")

    def unconfigured(*args, **kwargs):
        raise SearchNotConfigured("搜索未配置")

    monkeypatch.setattr(platform_search, "search_web", unconfigured)

    with pytest.raises(SearchNotConfigured):
        search_ecommerce_platforms("iPhone 17 价格", platforms=("jd",))


def test_search_ecommerce_platforms_strips_platform_mentions_from_site_query(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "ecommerce_enabled", True)
    monkeypatch.setattr(settings, "ecommerce_platforms", "jd")
    monkeypatch.setattr(settings, "ecommerce_query_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "search_results_per_engine", 5)

    queries = []

    def fake_search(query, **kwargs):
        queries.append(query)
        return []

    monkeypatch.setattr(platform_search, "search_web", fake_search)

    search_ecommerce_platforms("京东 iPhone 17 价格", platforms=("jd",))

    assert queries == ["iPhone 17 价格 site:jd.com"]
