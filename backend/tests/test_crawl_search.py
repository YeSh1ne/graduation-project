from __future__ import annotations

import httpx
import pytest

from app.core.config import settings
from app.search.base import SearchError
from app.search.crawl_search import CrawlSearchProvider
from app.search.service import get_search_provider


HTML = """
<html><body>
  <div class="res-list">
    <h3><a data-mdurl="https://www.thepaper.cn/newsDetail_forward_1"
           href="https://www.so.com/link?m=abc"><em>人工智能</em>融资新闻</a></h3>
    <p class="res-desc">2026年12月3日 - 人工智能行业发生多起融资事件。</p>
    <div class="g-linkinfo"><cite>www.thepaper.cn</cite></div>
  </div>
  <div class="res-list">
    <h3><a href="https://www.so.com/link?m=redirect">只有站内跳转</a></h3>
    <p class="res-desc">没有真实链接，应跳过。</p>
  </div>
  <div class="res-list">
    <h3><a data-mdurl="https://www.so.com/link?m=2">360 内部卡片</a></h3>
  </div>
  <div class="res-list">
    <h3><a data-mdurl="https://example.com/news/2">第二条结果</a></h3>
    <p class="res-desc">没有日期前缀的摘要</p>
    <div class="g-linkinfo"><cite>example.com</cite></div>
  </div>
  <div class="res-list">
    <h3><a data-mdurl="https://news.so.com/ns?q=聚合">新闻聚合</a></h3>
  </div>
</body></html>
"""

BLOCK_TEXT_HTML = """
<html><body>
  <div class="res-list">
    <h3><a data-mdurl="https://www.taobao.com/list/item/demo.htm">iPhone 17 淘宝商品</a></h3>
    <p>2026年2月25日 - 全新未激活的 iPhone 17 价格对比，天猫更便宜。</p>
    <div class="g-linkinfo"><cite>www.taobao.com</cite></div>
    <span>反馈</span>
  </div>
  <div class="res-list">
    <h3><a data-mdurl="https://item.jd.com/100209296355.html">京东 iPhone 17</a></h3>
    <p>京东JD.COM提供苹果iPhone 17正品行货，商品参数和用户评价。</p>
  </div>
</body></html>
"""


def test_crawl_provider_parses_so360_results() -> None:
    results = CrawlSearchProvider.parse_html(HTML, limit=5)

    assert len(results) == 2
    first, second = results
    assert first.title == "人工智能融资新闻"
    assert first.url == "https://www.thepaper.cn/newsDetail_forward_1"
    assert first.source == "www.thepaper.cn"
    assert first.published_hint == "2026年12月3日"
    assert first.snippet == "人工智能行业发生多起融资事件。"
    assert first.rank == 1
    assert first.engine == "so360"

    assert second.title == "第二条结果"
    assert second.url == "https://example.com/news/2"
    assert second.published_hint is None
    assert second.rank == 2


def test_crawl_provider_respects_limit() -> None:
    results = CrawlSearchProvider.parse_html(HTML, limit=1)
    assert [item.title for item in results] == ["人工智能融资新闻"]


def test_crawl_provider_extracts_snippet_without_res_desc() -> None:
    results = CrawlSearchProvider.parse_html(BLOCK_TEXT_HTML, limit=5)

    assert len(results) == 2
    first, second = results
    assert first.title == "iPhone 17 淘宝商品"
    assert first.snippet == "全新未激活的 iPhone 17 价格对比，天猫更便宜。"
    assert first.published_hint == "2026年2月25日"
    assert second.snippet == "京东JD.COM提供苹果iPhone 17正品行货，商品参数和用户评价。"
    assert second.published_hint is None


def test_crawl_provider_requests_search_page_and_parses() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "人工智能 融资"
        assert request.headers["user-agent"]
        return httpx.Response(
            200,
            text=HTML,
            headers={"content-type": "text/html; charset=utf-8"},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = CrawlSearchProvider(client=client)

    results = provider.search("人工智能 融资", engine="so360", limit=2)

    assert [item.url for item in results] == [
        "https://www.thepaper.cn/newsDetail_forward_1",
        "https://example.com/news/2",
    ]


def test_crawl_provider_detects_captcha_page() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="<html><head><title>安全验证码-独立验证</title></head><body></body></html>",
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = CrawlSearchProvider(client=client)

    with pytest.raises(SearchError, match="安全验证"):
        provider.search("测试", engine="so360", limit=5)


def test_crawl_provider_detects_access_abnormal_page() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="<html><head><title>访问异常页面</title></head><body></body></html>",
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = CrawlSearchProvider(client=client)

    with pytest.raises(SearchError, match="访问异常"):
        provider.search("淘宝什么东西卖得比较好", engine="so360", limit=5)


def test_crawl_provider_rejects_unsupported_engine() -> None:
    provider = CrawlSearchProvider()
    with pytest.raises(SearchError, match="暂不支持"):
        provider.search("测试", engine="bing", limit=5)


def test_get_search_provider_only_supports_crawler(monkeypatch) -> None:
    for name in ("crawl", "crawler", "baidu", "so360", "360"):
        monkeypatch.setattr(settings, "search_provider", name)
        assert isinstance(get_search_provider(), CrawlSearchProvider)

    for name in ("unknown", "legacy", "disabled"):
        monkeypatch.setattr(settings, "search_provider", name)
        with pytest.raises(SearchError, match="不支持的搜索提供方"):
            get_search_provider()
