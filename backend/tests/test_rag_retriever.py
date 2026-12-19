from app.core.config import settings
from app.rag import retriever
from app.rag.retriever import retrieve


def _chunk(chunk_id: int, document_id: int, title: str, url: str, score: float):
    return (
        f"vector-{chunk_id}",
        f"内容 {chunk_id}",
        {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "title": title,
            "source": "测试来源",
            "source_url": url,
            "publish_time": "2026-12-16T10:00:00",
        },
        score,
    )


def _install(monkeypatch, rows, total: int = 100):
    class FakeCollection:
        def __init__(self) -> None:
            self.last_n_results = 0

        def count(self) -> int:
            return total

        def query(self, query_embeddings, n_results, include):
            self.last_n_results = n_results
            return {
                "ids": [[row[0] for row in rows]],
                "documents": [[row[1] for row in rows]],
                "metadatas": [[row[2] for row in rows]],
                "distances": [[1.0 - row[3] for row in rows]],
            }

    collection = FakeCollection()
    monkeypatch.setattr(retriever, "get_collection", lambda: collection)
    monkeypatch.setattr(retriever, "embed_query", lambda _: [0.1])
    return collection


def test_retrieve_filters_low_scores_and_dedupes_articles(monkeypatch) -> None:
    rows = [
        _chunk(1, 10, "文章A", "https://example.com/a", 0.92),
        _chunk(2, 10, "文章A", "https://example.com/a", 0.90),
        _chunk(3, 20, "文章B", "https://example.com/b", 0.85),
        _chunk(4, 30, "文章A-转载", "https://example.com/a/", 0.80),
        _chunk(5, 40, "文章C", "https://example.com/c", 0.54),
        _chunk(6, 50, "文章D", "https://example.com/d", 0.60),
    ]
    _install(monkeypatch, rows)

    results = retrieve("测试问题", top_k=5, min_score=0.55)

    assert [item.document_id for item in results] == [10, 20, 50]
    assert [item.score for item in results] == [0.92, 0.85, 0.60]


def test_retrieve_dedupes_same_url_with_different_scheme_and_fragment(monkeypatch) -> None:
    rows = [
        _chunk(1, 10, "同一篇文章", "https://Example.com/news/1/", 0.91),
        _chunk(2, 20, "同一篇文章", "http://example.com/news/1#section", 0.88),
    ]
    _install(monkeypatch, rows)

    results = retrieve("测试问题", top_k=5, min_score=0.5)

    assert [(item.document_id, item.chunk_id) for item in results] == [(10, 1)]


def test_retrieve_returns_empty_when_all_scores_are_below_threshold(monkeypatch) -> None:
    _install(
        monkeypatch,
        [_chunk(1, 10, "无关文章", "https://example.com/irrelevant", 0.50)],
    )

    assert retrieve("今天天气怎么样", top_k=5, min_score=0.55) == []


def test_retrieve_uses_a_candidate_pool_larger_than_top_k(monkeypatch) -> None:
    rows = [_chunk(1, 10, "文章A", "https://example.com/a", 0.9)]
    collection = _install(monkeypatch, rows)
    monkeypatch.setattr(settings, "rag_candidate_k", 25)

    retrieve("测试问题", top_k=5, min_score=0.5)

    assert collection.last_n_results == 25
