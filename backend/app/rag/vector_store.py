"""Chroma 嵌入式向量库封装。"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.core.config import settings
from app.core.paths import resolve_project_path


@lru_cache(maxsize=1)
def get_chroma_client() -> Any:
    import chromadb

    return chromadb.PersistentClient(
        path=str(resolve_project_path(settings.chroma_path))
    )


@lru_cache(maxsize=1)
def get_collection() -> Any:
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=settings.rag_collection,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": settings.embedding_model,
        },
    )


def upsert_chunks(
    *,
    ids: list[str],
    embeddings: list[list[float]],
    documents: list[str],
    metadatas: list[dict[str, Any]],
) -> None:
    if not ids:
        return
    get_collection().upsert(
        ids=ids,
        embeddings=embeddings,
        documents=documents,
        metadatas=metadatas,
    )


def delete_chunks(ids: list[str]) -> None:
    if not ids:
        return
    get_collection().delete(ids=ids)


def close_chroma_client() -> None:
    """关闭 Chroma 客户端并清理缓存，避免 Windows 上 HNSW 索引未落盘。"""
    if get_chroma_client.cache_info().currsize:
        get_chroma_client().close()
    get_chroma_client.cache_clear()
    get_collection.cache_clear()
