"""本地文档采集/切片/向量化入库。

支持的文件：
- .txt / .md
- .html / .htm
- .jsonl（每行一个 {"title","content","source","source_url","publish_time","category"}）
- .json（对象、对象数组，或 {"documents": [...]} 形式）

示例：
    python -m app.rag.ingest app\\eval\\datasets\\sample_docs.jsonl
    python -m app.rag.ingest ..\\data\\raw --category 商业资讯
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from sqlalchemy import select

from app.core.config import settings
from app.db import SessionLocal, init_db
from app.db.models import Chunk, Document
from app.rag.embedding import embed_texts
from app.rag.text import clean_text, sha256_text, split_chunks
from app.rag.vector_store import close_chroma_client, delete_chunks, upsert_chunks

SUPPORTED_SUFFIXES = {".txt", ".md", ".html", ".htm", ".jsonl", ".json"}


@dataclass
class RawDocument:
    title: str
    content: str
    source: str = "本地文件"
    source_url: str | None = None
    publish_time: datetime | None = None
    category: str | None = None


def _parse_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _document_from_mapping(item: Any, path: Path, line_no: int | None = None) -> RawDocument:
    if not isinstance(item, dict):
        raise ValueError(f"{path} 第 {line_no or 1} 条不是 JSON 对象")

    content = item.get("content") or item.get("text") or item.get("内容")
    if not isinstance(content, str) or not content.strip():
        raise ValueError(f"{path} 第 {line_no or 1} 条缺少 content 文本")
    title = item.get("title") or item.get("标题") or path.stem

    return RawDocument(
        title=str(title),
        content=content,
        source=str(item.get("source") or "本地文件"),
        source_url=(str(item["source_url"]) if item.get("source_url") else None),
        publish_time=_parse_datetime(
            item.get("publish_time") or item.get("publishTime")
        ),
        category=(str(item["category"]) if item.get("category") else None),
    )


def _load_html(path: Path) -> list[RawDocument]:
    soup = BeautifulSoup(path.read_text(encoding="utf-8-sig"), "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(" ", strip=True) if soup.title else path.stem
    content = soup.get_text("\n")
    return [
        RawDocument(
            title=title or path.stem,
            content=content,
            source="本地文件",
            source_url=None,
        )
    ]


def _load_plain(path: Path) -> list[RawDocument]:
    return [
        RawDocument(
            title=path.stem,
            content=path.read_text(encoding="utf-8-sig"),
            source="本地文件",
            source_url=None,
        )
    ]


def _load_jsonl(path: Path) -> list[RawDocument]:
    documents: list[RawDocument] = []
    text = path.read_text(encoding="utf-8-sig")
    for line_no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        documents.append(_document_from_mapping(json.loads(line), path, line_no))
    return documents


def _load_json(path: Path) -> list[RawDocument]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("documents"), list):
        items = payload["documents"]
    else:
        items = [payload]
    return [_document_from_mapping(item, path, index) for index, item in enumerate(items, 1)]


def load_file(path: Path) -> list[RawDocument]:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return _load_plain(path)
    if suffix in {".html", ".htm"}:
        return _load_html(path)
    if suffix == ".jsonl":
        return _load_jsonl(path)
    if suffix == ".json":
        return _load_json(path)
    raise ValueError(f"不支持的资料格式：{path.suffix}")


def iter_source_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.exists():
        raise FileNotFoundError(f"资料路径不存在：{path}")
    return sorted(
        item
        for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in SUPPORTED_SUFFIXES
    )


def ingest_document(
    raw: RawDocument,
    *,
    default_category: str | None = None,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> int | None:
    """入库单篇文档。返回切片数；内容重复时返回 None。"""
    content = clean_text(raw.content)
    if not content:
        return 0

    title = (raw.title or "未命名资料").strip()[:500] or "未命名资料"
    source = (raw.source or "本地文件").strip() or "本地文件"
    category = (raw.category or default_category or "").strip()
    content_hash = sha256_text(content)
    pieces = split_chunks(
        content,
        chunk_size=chunk_size or settings.rag_chunk_size,
        overlap=overlap if overlap is not None else settings.rag_chunk_overlap,
    )
    if not pieces:
        return 0

    with SessionLocal() as db:
        existing_id = db.scalar(
            select(Document.id).where(Document.content_hash == content_hash)
        )
        if existing_id is not None:
            return None

        document = Document(
            source=source,
            source_url=raw.source_url,
            title=title,
            content=content,
            publish_time=raw.publish_time,
            category=category or None,
            content_hash=content_hash,
            version=1,
            status="ACTIVE",
        )
        db.add(document)
        db.flush()

        chunks: list[Chunk] = []
        for index, piece in enumerate(pieces):
            vector_id = f"{content_hash}-v{document.version}-{index}"
            chunks.append(
                Chunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=piece,
                    token_count=len(piece),
                    vector_id=vector_id,
                    chunk_metadata={},
                    doc_version=document.version,
                )
            )
        db.add_all(chunks)
        db.flush()

        publish_time = raw.publish_time.isoformat() if raw.publish_time else ""
        metadatas: list[dict[str, Any]] = []
        for chunk in chunks:
            metadata = {
                "document_id": document.id,
                "chunk_id": chunk.id,
                "chunk_index": chunk.chunk_index,
                "title": title,
                "source": source,
                "source_url": raw.source_url or "",
                "publish_time": publish_time,
                "category": category,
                "content_hash": content_hash,
                "doc_version": document.version,
            }
            chunk.chunk_metadata = metadata
            metadatas.append(metadata)

        # 标题也参与向量文本，短查询命中率更高。
        embeddings = embed_texts([f"{title}\n{chunk.content}" for chunk in chunks])
        vector_ids = [chunk.vector_id for chunk in chunks]
        upserted_ids: list[str] = []
        try:
            upsert_chunks(
                ids=vector_ids,
                embeddings=embeddings,
                documents=[chunk.content for chunk in chunks],
                metadatas=metadatas,
            )
            upserted_ids = vector_ids
            db.commit()
        except Exception:
            db.rollback()
            try:
                delete_chunks(upserted_ids)
            except Exception:  # noqa: BLE001 - 清理失败不能覆盖原始异常
                pass
            raise

        return len(chunks)


def ingest_path(
    path: str | Path,
    *,
    default_category: str | None = None,
    chunk_size: int | None = None,
    overlap: int | None = None,
) -> dict[str, int]:
    init_db()
    source_path = Path(path).expanduser().resolve()
    files = iter_source_files(source_path)

    stats = {"files": len(files), "documents": 0, "chunks": 0, "skipped": 0}
    for file_path in files:
        for raw in load_file(file_path):
            result = ingest_document(
                raw,
                default_category=default_category,
                chunk_size=chunk_size,
                overlap=overlap,
            )
            if result is None:
                stats["skipped"] += 1
                print(f"[SKIP] 重复内容：{raw.title}")
                continue
            stats["documents"] += 1
            stats["chunks"] += result
            print(f"[OK] {raw.title} -> {result} chunks")
    return stats


def _main() -> None:
    parser = argparse.ArgumentParser(description="本地资料入库（Chroma + SQLite）")
    parser.add_argument("path", help="单个文件或目录，例如 app\\eval\\datasets\\sample_docs.jsonl")
    parser.add_argument("--category", default=None, help="未提供 category 的文档使用的分类")
    parser.add_argument("--chunk-size", type=int, default=None)
    parser.add_argument("--overlap", type=int, default=None)
    args = parser.parse_args()

    try:
        stats = ingest_path(
            args.path,
            default_category=args.category,
            chunk_size=args.chunk_size,
            overlap=args.overlap,
        )
        print(
            "完成：files={files}, documents={documents}, chunks={chunks}, skipped={skipped}".format(
                **stats
            )
        )
    finally:
        close_chroma_client()


if __name__ == "__main__":
    _main()
