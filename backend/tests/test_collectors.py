"""真实资讯采集器的离线解析测试。"""

from __future__ import annotations

from datetime import datetime

from app.rag.collectors import (
    parse_chinanews_article,
    parse_chinanews_links,
    parse_tmtpost_article,
    parse_tmtpost_feed,
    parse_tmtpost_links,
)


def test_parse_chinanews_links() -> None:
    html = """
    <div class="content">
      <a href="/cj/2026/12-16/10749971.shtml">文章一</a>
      <a href="//www.chinanews.com.cn/cj/2026/12-16/10749971.shtml">重复</a>
      <a href="https://www.chinanews.com.cn/cj/2026/12-16/10749972.shtml?from=list">文章二</a>
      <a href="https://www.chinanews.com.cn/shipin/cj/1.shtml">视频</a>
      <a href="https://channel.chinanews.com.cn/u/cj/cj-chanjing.shtml">频道</a>
    </div>
    """
    links = parse_chinanews_links(html)
    assert [url for url, _ in links] == [
        "https://www.chinanews.com.cn/cj/2026/12-16/10749971.shtml",
        "https://www.chinanews.com.cn/cj/2026/12-16/10749972.shtml",
    ]


def test_parse_chinanews_article() -> None:
    html = """
    <html><head><meta charset="utf-8"><title>测试标题 - 中国新闻网</title></head>
    <body>
      <h1>测试标题</h1>
      <div class="content">
        <div class="content_left_time">2026年12月16日 20:38　来源： 中国新闻网</div>
        <div class="source">来源： 中国新闻网</div>
      </div>
      <div class="left_zw"><p>这是第一段正文。</p><p>这是第二段正文。</p></div>
    </body></html>
    """
    document = parse_chinanews_article(
        html, "https://www.chinanews.com.cn/cj/2026/12-16/10749971.shtml"
    )
    assert document is not None
    assert document.title == "测试标题"
    assert document.source == "中国新闻网"
    assert document.publish_time == datetime(2026, 12, 16, 20, 38)
    assert "这是第二段正文" in document.content
    assert document.source_url.endswith("/10749971.shtml")


def test_parse_tmtpost_links() -> None:
    html = """
    <a href="/8242840.html">文章一</a>
    <a href="https://www.tmtpost.com/8242841.html">文章二</a>
    <a href="/video/123.html">视频</a>
    <a href="https://www.tmtpost.com/user/1">作者</a>
    """
    links = parse_tmtpost_links(html)
    assert [url for url, _ in links] == [
        "https://www.tmtpost.com/8242840.html",
        "https://www.tmtpost.com/8242841.html",
    ]


def test_parse_tmtpost_article() -> None:
    html = """
    <html><head>
      <meta property="og:title" content="测试标题-钛媒体官方网站">
    </head><body>
      <div class="time">2026.12.16 14:16</div>
      <article><p>第一段正文。</p><p>第二段正文。</p></article>
    </body></html>
    """
    document = parse_tmtpost_article(
        html, "https://www.tmtpost.com/8242840.html"
    )
    assert document is not None
    assert document.title == "测试标题"
    assert document.source == "钛媒体"
    assert document.publish_time == datetime(2026, 12, 16, 14, 16)
    assert "第二段正文" in document.content


def test_parse_tmtpost_feed() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <item>
          <title>RSS 测试文章</title>
          <link>https://www.tmtpost.com/8242840.html</link>
          <pubDate>Wed, 16 Dec 2026 20:25:58 +0800</pubDate>
          <content:encoded><![CDATA[
            <p>这是 RSS 中的第一段。</p>
            <p>这是 RSS 中的第二段。</p>
            <p>这里补充足够长的正文，用于验证全文解析和最短正文长度过滤规则，确保测试数据不会被当作无效文章跳过。</p>
            <p>此外，还需要再补充一段测试内容，使得正文字符数超过采集器设置的最短正文长度阈值，以保证这条 RSS 文章能够进入后续的去重、切片和向量化流程。</p>
          ]]></content:encoded>
        </item>
      </channel>
    </rss>
    """
    documents = parse_tmtpost_feed(xml)
    assert len(documents) == 1
    assert documents[0].title == "RSS 测试文章"
    assert documents[0].publish_time == datetime(2026, 12, 16, 20, 25, 58)
    assert "RSS 中的第二段" in documents[0].content
