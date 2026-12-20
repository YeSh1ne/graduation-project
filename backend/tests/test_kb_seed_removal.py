from __future__ import annotations

import uuid

from sqlalchemy import select

from app.db import SessionLocal, init_db
from app.db.models import Chunk, Document
from app.rag import collectors
from app.rag.collectors import remove_seed_documents


def test_remove_seed_documents_keeps_search_documents(monkeypatch) -> None:
    init_db()
    deleted: list[str] = []
    monkeypatch.setattr(
        collectors, "delete_chunks", lambda ids: deleted.extend(ids)
    )
    suffix = uuid.uuid4().hex[:10]

    with SessionLocal() as db:
        seed = Document(
            source="中国新闻网",
            source_url=f"https://www.chinanews.com.cn/cj/{suffix}.shtml",
            title="种子文档",
            content="种子文档正文",
            content_hash=uuid.uuid4().hex,
            category="商业资讯",
            status="ACTIVE",
            version=1,
        )
        tmt = Document(
            source="钛媒体",
            source_url=f"https://www.tmtpost.com/{suffix}.html",
            title="种子文档二",
            content="种子文档二正文",
            content_hash=uuid.uuid4().hex,
            category="商业资讯",
            status="ACTIVE",
            version=1,
        )
        search = Document(
            source="finance.sina.com.cn",
            source_url=f"https://finance.sina.com.cn/{suffix}.shtml",
            title="搜索入库文档",
            content="搜索入库正文",
            content_hash=uuid.uuid4().hex,
            category="通用查询",
            status="ACTIVE",
            version=1,
        )
        site_fallback = Document(
            source="中国新闻网（站内检索）",
            source_url=f"https://www.chinanews.com.cn/cj/2026/12-20/{suffix}.shtml",
            title="固定站点降级入库文档",
            content="固定站点降级入库正文",
            content_hash=uuid.uuid4().hex,
            category="商业资讯",
            status="ACTIVE",
            version=1,
        )
        db.add_all([seed, tmt, search, site_fallback])
        db.flush()
        db.add_all(
            [
                Chunk(
                    document_id=seed.id,
                    chunk_index=0,
                    content="种子",
                    token_count=2,
                    vector_id=f"seed-a-{suffix}",
                    doc_version=1,
                ),
                Chunk(
                    document_id=tmt.id,
                    chunk_index=0,
                    content="种子二",
                    token_count=3,
                    vector_id=f"seed-b-{suffix}",
                    doc_version=1,
                ),
                Chunk(
                    document_id=search.id,
                    chunk_index=0,
                    content="搜索",
                    token_count=2,
                    vector_id=f"search-{suffix}",
                    doc_version=1,
                ),
            ]
        )
        db.commit()
        seed_ids = [seed.id, tmt.id]
        search_id = search.id
        site_fallback_id = site_fallback.id

    result = remove_seed_documents()

    assert result == {"documents": 2, "chunks": 2, "vectors": 2}
    assert sorted(deleted) == sorted([f"seed-a-{suffix}", f"seed-b-{suffix}"])

    with SessionLocal() as db:
        assert all(db.get(Document, item) is None for item in seed_ids)
        assert db.get(Document, search_id) is not None
        assert db.get(Document, site_fallback_id) is not None
        assert db.scalars(select(Chunk).where(Chunk.document_id.in_(seed_ids))).all() == []
        remaining = db.scalars(
            select(Chunk).where(Chunk.document_id == search_id)
        ).all()
        assert [chunk.vector_id for chunk in remaining] == [f"search-{suffix}"]

    # 幂等：没有种子文档时不再删除任何向量。
    monkeypatch.setattr(
        collectors,
        "delete_chunks",
        lambda ids: (_ for _ in ()).throw(AssertionError("不应再删除向量")),
    )
    assert remove_seed_documents() == {"documents": 0, "chunks": 0, "vectors": 0}