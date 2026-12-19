"""客服 FAQ Skill：只检索明确标记为客服/FAQ 的本地知识库文档。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db import SessionLocal
from app.db.models import Document
from app.rag.retriever import retrieve
from app.skills.base import SkillContext

_FAQ_CATEGORIES = ("customer_service", "faq", "product_faq")


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    query = arguments["query"].strip()
    top_k = int(arguments.get("top_k", 5))
    with SessionLocal() as db:
        document_ids = list(
            db.scalars(
                select(Document.id).where(
                    Document.status == "ACTIVE",
                    Document.category.in_(_FAQ_CATEGORIES),
                )
            ).all()
        )

    chunks = retrieve(query, top_k=top_k, document_ids=document_ids)
    return {
        "query": query,
        "count": len(chunks),
        "results": [chunk.to_dict() for chunk in chunks],
    }
