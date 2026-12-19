from __future__ import annotations

from app.services.citations import select_used_citations


def _citations() -> list[dict[str, object]]:
    return [
        {"index": 1, "document_id": 11, "chunk_id": 101, "title": "来源一"},
        {"index": 2, "document_id": 12, "chunk_id": 102, "title": "来源二"},
        {"index": 3, "document_id": 13, "chunk_id": 103, "title": "来源三"},
    ]


def test_select_used_citations_keeps_retrieval_order_and_ignores_duplicates() -> None:
    selected = select_used_citations("结论见 [3]，复述见 [1] 和 [3]。", _citations())
    assert [item["index"] for item in selected] == [1, 3]


def test_select_used_citations_supports_cjk_brackets_and_ignores_invalid() -> None:
    selected = select_used_citations("依据【2】与 [99]、[abc]。", _citations())
    assert [item["index"] for item in selected] == [2]


def test_select_used_citations_returns_empty_without_citation_markers() -> None:
    assert select_used_citations("没有引用任何资料。", _citations()) == []
    assert select_used_citations("", _citations()) == []
    assert select_used_citations("引用 [1]。", []) == []
