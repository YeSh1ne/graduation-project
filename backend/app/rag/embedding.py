"""Embedding 模型加载与向量化。"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.core.config import settings


@lru_cache(maxsize=1)
def get_embedding_model() -> Any:
    """懒加载 SentenceTransformer；默认只读本地缓存，避免 Hugging Face 超时。"""
    from sentence_transformers import SentenceTransformer

    try:
        return SentenceTransformer(
            settings.embedding_model,
            device=settings.embedding_device,
            local_files_only=settings.embedding_local_files_only,
        )
    except Exception as exc:  # noqa: BLE001 - 给用户可执行的下一步提示
        raise RuntimeError(
            f"加载 Embedding 模型 {settings.embedding_model!r} 失败。"
            "请确认模型已下载到本机 Hugging Face 缓存，或在 .env 中修正 "
            "EMBEDDING_MODEL / EMBEDDING_LOCAL_FILES_ONLY。"
        ) from exc


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model = get_embedding_model()
    vectors = model.encode(
        texts,
        batch_size=settings.embedding_batch_size,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return [vector.tolist() for vector in vectors]


def embed_query(query: str) -> list[float]:
    return embed_texts([query])[0]
