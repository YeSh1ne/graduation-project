from __future__ import annotations

import httpx

from app.core.config import settings
from app.search.crawler import (
    clear_robots_cache,
    fetch_page,
    parse_html,
)


SAMPLE_HTML = """
<html>
<head>
  <title>页面标题回退</title>
  <meta property="og:title" content="测试文章标题">
  <meta property="og:site_name" content="测试来源">
  <meta property="article:published_time" content="2026-12-17T10:30:00+08:00">
</head>
<body>
  <nav>首页 导航 广告</nav>
  <article>
    <h1>测试文章标题</h1>
    <p>第一段正文用于测试正文抽取。这里补充较多文字，确保内容长度达到通用阈值，并且不会因为过短而被过滤掉。</p>
    <p>第二段正文继续提供信息。通用抓取器应当忽略导航和页脚，保留文章主要段落，并记录来源、发布时间与原始 HTML。</p>
    <p>第三段正文说明同一篇文章在搜索结果中可能来自不同搜索引擎。后续入库会按链接与内容去重，引用时仍然保留原始来源。</p>
  </article>
  <footer>页脚噪声内容</footer>
</body>
</html>
"""


def test_parse_html_extracts_metadata_and_clean_body(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_fetch_min_chars", 50)

    page = parse_html(SAMPLE_HTML, "https://example.com/news/1")

    assert page is not None
    assert page.title == "测试文章标题"
    assert page.source == "测试来源"
    assert page.publish_time is not None
    assert page.publish_time.year == 2026
    assert "第一段正文" in page.content
    assert "页脚噪声" not in page.content
    assert "首页 导航" not in page.content
    assert page.raw_html == SAMPLE_HTML


def test_parse_html_returns_none_for_too_short_content(monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_fetch_min_chars", 200)
    assert parse_html("<html><body><p>短正文</p></body></html>", "https://example.com") is None


def test_fetch_page_rejects_private_hosts() -> None:
    requested = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requested
        requested = True
        return httpx.Response(200, text=SAMPLE_HTML)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert fetch_page("http://127.0.0.1/private", client=client, respect_robots=False) is None
        assert fetch_page("http://localhost/a", client=client, respect_robots=False) is None

    assert requested is False


def test_fetch_page_obeys_robots_txt(monkeypatch) -> None:
    clear_robots_cache()
    monkeypatch.setattr(settings, "search_fetch_min_chars", 50)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /blocked\n")
        return httpx.Response(
            200,
            text=SAMPLE_HTML,
            headers={"content-type": "text/html; charset=utf-8"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert (
            fetch_page("https://example.com/blocked", client=client, respect_robots=True)
            is None
        )
        page = fetch_page("https://example.com/blocked", client=client, respect_robots=False)

    assert page is not None
    clear_robots_cache()
