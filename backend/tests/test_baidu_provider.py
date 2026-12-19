from __future__ import annotations

import httpx
import pytest

from app.core.config import settings
from app.search.baidu import BaiduCrawlProvider
from app.search.base import SearchError
from app.search.crawl_search import CrawlSearchProvider
from app.search.service import get_search_provider, search_web


BAIDU_HTML = """
<html><head><title>人工智能 融资_百度搜索</title></head><body>
  <div class="result c-container xpath-log new-pmd" tpl="www_index">
    <h3><a href="http://www.baidu.com/link?url=abc">人工智能融资新闻</a></h3>
    <span class="prefix-time_650Xx">3天前</span>
    <span class="summary-text_15QGa">人工智能行业发生多起融资事件。</span>
    <div class="cosc-source"><span class="cosc-source-text">澎湃新闻</span></div>
  </div>
  <div class="result c-container" tpl="www_index">
    <h3><a href="https://example.com/news/2">第二条结果</a></h3>
    <div class="c-abstract">第二条摘要</div>
  </div>
  <div class="result c-container" tpl="www_index">
    <h3><a href="https://example.com/news/2#section">重复结果</a></h3>
  </div>
</body></html>
"""

SO360_HTML = """
<html><body><div class="res-list">
  <h3><a data-mdurl="https://example.com/360">360 兜底结果</a></h3>
  <p class="res-desc">百度失败后仍返回结果。</p>
</div></body></html>
"""


def test_baidu_build_params_limits_result_count() -> None:
    provider = BaiduCrawlProvider()

    assert provider.build_params("人工智能 融资", limit=100) == {
        "wd": "人工智能 融资"
    }
    with pytest.raises(SearchError, match="仅支持"):
        provider.build_params("测试", engine="so360")


def test_baidu_search_parses_html_and_resolves_redirects() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        if request.url.path == "/s":
            assert request.url.params["wd"] == "人工智能 融资"
            assert "rn" not in request.url.params
            return httpx.Response(200, text=BAIDU_HTML)
        if request.url.path == "/link":
            return httpx.Response(
                302,
                headers={
                    "location": "https://www.thepaper.cn/newsDetail_forward_1"
                },
            )
        raise AssertionError(f"不应下载最终文章：{request.url}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = BaiduCrawlProvider(client=client, resolve_delay=0)

    results = provider.search("人工智能 融资", limit=5)

    assert len(results) == 2
    first, second = results
    assert first.title == "人工智能融资新闻"
    assert first.url == "https://www.thepaper.cn/newsDetail_forward_1"
    assert first.snippet == "人工智能行业发生多起融资事件。"
    assert first.source == "澎湃新闻"
    assert first.published_hint == "3天前"
    assert first.engine == "baidu"
    assert first.rank == 1
    assert second.url == "https://example.com/news/2"
    assert second.source == "example.com"
    assert second.snippet == "第二条摘要"
    assert second.rank == 2
    assert len(requests) == 2


def test_baidu_redirect_chain_and_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        locations = {
            "first": "https://www.baidu.com/link?url=second",
            "second": "https://example.com/final",
        }
        return httpx.Response(
            302,
            headers={"location": locations[request.url.params["url"]]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = BaiduCrawlProvider(client=client, resolve_delay=0)

    assert provider._resolve_redirect(
        client, "https://www.baidu.com/link?url=first"
    ) == "https://example.com/final"

    limited = BaiduCrawlProvider(client=client, resolve_delay=0, max_redirects=1)
    assert limited._resolve_redirect(
        client, "https://www.baidu.com/link?url=first"
    ) == ""


def test_baidu_parse_html_without_client_only_keeps_direct_urls() -> None:
    results = BaiduCrawlProvider(resolve_delay=0).parse_html(BAIDU_HTML)

    assert len(results) == 1
    assert results[0].url == "https://example.com/news/2"


def test_baidu_search_detects_security_challenge() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="<html><head><title>百度安全验证</title></head><body>请输入验证码</body></html>",
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = BaiduCrawlProvider(client=client, resolve_delay=0)

    with pytest.raises(SearchError, match="安全验证"):
        provider.search("测试")


def test_baidu_search_reports_http_error() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    )
    provider = BaiduCrawlProvider(client=client, resolve_delay=0)

    with pytest.raises(SearchError, match="HTTP 503"):
        provider.search("测试")


def test_crawl_provider_dispatches_baidu() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/link":
            return httpx.Response(
                302, headers={"location": "https://example.com/resolved"}
            )
        assert request.url.params["wd"] == "测试"
        return httpx.Response(200, text=BAIDU_HTML)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = CrawlSearchProvider(client=client)

    results = provider.search("测试", engine="baidu", limit=1)

    assert len(results) == 1
    assert results[0].engine == "baidu"
    assert results[0].url == "https://example.com/resolved"


def test_baidu_failure_falls_back_to_so360() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.baidu.com":
            return httpx.Response(
                200,
                text="<html><head><title>百度安全验证</title></head><body>验证码</body></html>",
            )
        return httpx.Response(200, text=SO360_HTML)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = CrawlSearchProvider(client=client)

    results = search_web(
        "测试", engines="baidu,so360", provider=provider, per_engine=2
    )

    assert len(results) == 1
    assert results[0].title == "360 兜底结果"
    assert results[0].engine == "so360"


def test_get_search_provider_baidu_uses_crawler(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_provider", "baidu")

    assert isinstance(get_search_provider(), CrawlSearchProvider)
