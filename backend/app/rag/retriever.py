"""向量检索（第一版：只做向量召回，混合检索/重排在后续阶段接入）。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

from app.core.config import settings
from app.rag.embedding import embed_query
from app.rag.vector_store import get_collection


@dataclass
class RetrievedChunk:
    chunk_id: int | None
    document_id: int | None
    title: str
    source: str
    source_url: str | None
    publish_time: str | None
    content: str
    score: float

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _metadata_str(metadata: dict[str, object], key: str) -> str | None:
    value = metadata.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _metadata_int(metadata: dict[str, object], key: str) -> int | None:
    value = metadata.get(key)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _normalize_source_url(source_url: str | None) -> str | None:
    """把同一篇文章的不同 URL 写法归一到同一个去重键。"""
    if not source_url:
        return None
    value = source_url.strip()
    if not value:
        return None
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return value.rstrip("/") or value
    path = parts.path.rstrip("/") or "/"
    query = f"?{parts.query}" if parts.query else ""
    # 忽略 http/https 差异、域名大小写、fragment 和末尾斜杠。
    return f"{parts.netloc.lower()}{path}{query}"


def retrieve(
    query: str,
    top_k: int | None = None,
    *,
    min_score: float | None = None,
    document_ids: Sequence[int] | None = None,
) -> list[RetrievedChunk]:
    """召回相关片段：按分数过滤，同一文章/链接只保留最高分片段。"""
    query = query.strip()
    if not query:
        return []
    if document_ids is not None:
        document_ids = sorted({int(item) for item in document_ids})
        if not document_ids:
            return []

    limit = top_k if top_k is not None else settings.rag_top_k
    if limit <= 0:
        return []

    collection = get_collection()
    total = collection.count()
    if total == 0:
        return []

    candidate_limit = min(max(settings.rag_candidate_k, limit), total)
    threshold = settings.rag_min_score if min_score is None else min_score
    query_kwargs: dict[str, object] = {
        "query_embeddings": [embed_query(query)],
        "n_results": candidate_limit,
        "include": ["documents", "metadatas", "distances"],
    }
    if document_ids is not None:
        query_kwargs["where"] = {"document_id": {"$in": document_ids}}
    result = collection.query(**query_kwargs)

    ids = result.get("ids") or [[]]
    documents = result.get("documents") or [[]]
    metadatas = result.get("metadatas") or [[]]
    distances = result.get("distances") or [[]]

    chunks: list[RetrievedChunk] = []
    seen_documents: set[int] = set()
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    for vector_id, document, metadata, distance in zip(
        ids[0], documents[0], metadatas[0], distances[0]
    ):
        metadata = metadata or {}
        # cosine distance = 1 - cosine similarity；Chroma 也可能返回其它空间的数值。
        score = round(1.0 - float(distance), 4) if distance is not None else 0.0
        if score < threshold:
            continue

        chunk = RetrievedChunk(
            chunk_id=_metadata_int(metadata, "chunk_id"),
            document_id=_metadata_int(metadata, "document_id"),
            title=_metadata_str(metadata, "title") or "未命名资料",
            source=_metadata_str(metadata, "source") or "未知来源",
            source_url=_metadata_str(metadata, "source_url"),
            publish_time=_metadata_str(metadata, "publish_time"),
            content=document or "",
            score=score,
        )
        url_key = _normalize_source_url(chunk.source_url)
        title_key = chunk.title.strip().casefold()
        if url_key and url_key in seen_urls:
            continue
        if chunk.document_id is not None and chunk.document_id in seen_documents:
            continue
        if (
            not url_key
            and chunk.document_id is None
            and title_key in seen_titles
        ):
            continue

        chunks.append(chunk)
        if url_key:
            seen_urls.add(url_key)
        if chunk.document_id is not None:
            seen_documents.add(chunk.document_id)
        if not url_key and chunk.document_id is None and title_key:
            seen_titles.add(title_key)
        if len(chunks) >= limit:
            break
    return chunks


def _main() -> None:
    import argparse
    import json

    parser = argparse.ArgumentParser(description="向量检索调试")
    parser.add_argument("query", help="检索问题")
    parser.add_argument("--top-k", type=int, default=settings.rag_top_k)
    parser.add_argument("--min-score", type=float, default=settings.rag_min_score)
    args = parser.parse_args()

    results = retrieve(args.query, top_k=args.top_k, min_score=args.min_score)
    print(json.dumps([item.to_dict() for item in results], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()
