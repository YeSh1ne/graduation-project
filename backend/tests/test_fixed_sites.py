from __future__ import annotations

from app.rag import fixed_sites
from app.rag.fixed_sites import (
    CHINANEWS_FALLBACK_SOURCE,
    TMTPOST_FALLBACK_SOURCE,
    extract_query_keywords,
    is_relevant,
    keyword_match_count,
    required_keyword_matches,
    search_fixed_sites,
)

CHINANEWS_LIST_HTML = """
<html><body>
  <a href="https://www.chinanews.com.cn/cj/2026/12-20/100001.shtml">比亚迪发布新车型，行业关注销量表现</a>
  <a href="https://www.chinanews.com.cn/cj/2026/12-20/100002.shtml">某地开展冬季文旅活动</a>
</body></html>
"""

CHINANEWS_ARTICLE_HTML = """
<html><head><title>比亚迪发布新车型 - 中国新闻网</title></head>
<body><div class="content">
  <h1>比亚迪发布新车型，行业关注销量表现</h1>
  <div class="left_zw">
    比亚迪今日发布新车型，并公布最新销量数据。公司表示该车型将覆盖多个细分市场，
    续航与智能化配置均有提升。业内人士认为，新车型有望带动下一阶段销量增长，
    比亚迪同时介绍了渠道与服务网络安排，后续还将持续更新产品线并公布交付进展。
    更多细节将在后续报道中披露，消费者可通过公开渠道了解车型信息与销售政策。
  </div>
</div></body></html>
"""

TMTPOST_RSS_XML = """
<rss xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>人工智能企业完成新一轮融资</title>
      <link>https://www.tmtpost.com/700001.html</link>
      <pubDate>Sat, 20 Dec 2026 10:00:00 +0800</pubDate>
      <content:encoded><![CDATA[
        <p>人工智能企业今日宣布完成新一轮融资，资金将用于大模型研发与行业应用落地。
        公司表示本轮融资由多家机构参与，投后估值继续提升。团队计划扩大研发投入，
        推进人工智能产品在制造、金融与零售场景的商业化，并持续完善数据与服务能力。
        分析人士认为，人工智能行业融资节奏保持活跃，后续仍将有新的融资与合作消息。</p>
      ]]></content:encoded>
    </item>
  </channel>
</rss>
"""


def test_extract_query_keywords_drops_intent_words() -> None:
    keywords = extract_query_keywords("最近人工智能行业有哪些重要融资事件？")

    assert "人工智能" in keywords
    assert "融资" in keywords
    for word in ("最近", "哪些", "重要", "行业", "事件"):
        assert word not in keywords


def test_extract_query_keywords_keeps_entity_and_product_terms() -> None:
    keywords = extract_query_keywords("京东 iPhone 17 价格是多少")

    assert "京东" in keywords
    assert "iphone" in keywords
    assert "17" in keywords
    assert "多少" not in keywords


def test_keyword_relevance_requires_enough_matches() -> None:
    assert required_keyword_matches(1) == 1
    assert required_keyword_matches(2) == 2
    assert required_keyword_matches(3) == 2
    assert required_keyword_matches(4) == 3

    keywords = ("人工智能", "融资")
    assert keyword_match_count("人工智能企业完成融资", "", keywords) == 2
    assert is_relevant("人工智能企业完成融资", "正文", keywords) is True
    assert is_relevant("人工智能技术进展", "正文没有资本动态", keywords) is False
    assert is_relevant("无关文章", "正文无关", ()) is False


def test_search_fixed_sites_matches_chinanews_by_keywords(monkeypatch) -> None:
    def fake_fetch(url, session, timeout=25.0):
        if "scroll-news" in url:
            return CHINANEWS_LIST_HTML
        if "chinanews.com.cn/cj/" in url:
            return CHINANEWS_ARTICLE_HTML
        return "<html><body></body></html>"

    monkeypatch.setattr(fixed_sites, "_fetch_text", fake_fetch)

    outcome = search_fixed_sites("最近比亚迪销量怎么样", per_source=1, max_pages=1, delay=0.0)

    assert len(outcome.documents) == 1
    document = outcome.documents[0]
    assert document.source == CHINANEWS_FALLBACK_SOURCE
    assert "比亚迪" in document.title
    assert document.source_url == "https://www.chinanews.com.cn/cj/2026/12-20/100001.shtml"

    chinanews_call = next(
        call for call in outcome.tool_calls if call.get("source") == "中国新闻网"
    )
    assert chinanews_call["status"] == "ok"
    assert chinanews_call["documents"] == 1
    assert "比亚迪" in chinanews_call["keywords"]
    assert "销量" in chinanews_call["keywords"]
    assert outcome.errors == []


def test_search_fixed_sites_matches_tmtpost_rss(monkeypatch) -> None:
    def fake_fetch(url, session, timeout=25.0):
        if url == fixed_sites.TMT_RSS_URL:
            return TMTPOST_RSS_XML
        return "<html><body></body></html>"

    monkeypatch.setattr(fixed_sites, "_fetch_text", fake_fetch)

    outcome = search_fixed_sites("人工智能 融资 最新消息", per_source=1, max_pages=1, delay=0.0)

    tmt_documents = [
        doc for doc in outcome.documents if doc.source == TMTPOST_FALLBACK_SOURCE
    ]
    assert len(tmt_documents) == 1
    assert "融资" in tmt_documents[0].title
    tmt_call = next(
        call for call in outcome.tool_calls if call.get("source") == "钛媒体"
    )
    assert tmt_call["status"] == "ok"
    assert tmt_call["documents"] == 1


def test_search_fixed_sites_keeps_other_site_when_one_fails(monkeypatch) -> None:
    def fake_fetch(url, session, timeout=25.0):
        if "chinanews.com.cn" in url:
            raise RuntimeError("站点不可用")
        if url == fixed_sites.TMT_RSS_URL:
            return TMTPOST_RSS_XML
        return "<html><body></body></html>"

    monkeypatch.setattr(fixed_sites, "_fetch_text", fake_fetch)

    outcome = search_fixed_sites("人工智能 融资", per_source=1, max_pages=1, delay=0.0)

    assert any("固定站点检索失败（中国新闻网）" in error for error in outcome.errors)
    assert any(doc.source == TMTPOST_FALLBACK_SOURCE for doc in outcome.documents)
    chinanews_call = next(
        call for call in outcome.tool_calls if call.get("source") == "中国新闻网"
    )
    assert chinanews_call["status"] == "error"


def test_search_fixed_sites_returns_empty_when_no_keywords() -> None:
    outcome = search_fixed_sites("请问有哪些？", per_source=1, max_pages=1, delay=0.0)

    assert outcome.documents == []
    assert outcome.tool_calls == [
        {"tool": "fixed_site_search", "status": "skipped", "reason": "no_keywords"}
    ]