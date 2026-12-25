"""当前用户的会话与消息接口。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.errors import AppError
from app.core.responses import ok
from app.db.models import Conversation, Message, User
from app.db.session import get_db
from app.services.citations import select_used_citations

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])
Scene = Literal["BUSINESS_INFO", "CUSTOMER_SERVICE", "AUTO"]


def _normalize_title(value: str) -> str:
    title = value.strip()
    if not title:
        raise ValueError("title 不能为空")
    if len(title) > 200:
        raise ValueError("title 不能超过 200 个字符")
    return title


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    scene: Scene = "BUSINESS_INFO"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_title(value)


class SessionRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _normalize_title(value)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _conversation_dict(conversation: Conversation) -> dict[str, object]:
    return {
        "id": conversation.id,
        "title": conversation.title,
        "scene": conversation.scene,
        "workflow_id": conversation.workflow_id,
        "status": conversation.status,
        "created_at": _iso(conversation.created_at),
        "updated_at": _iso(conversation.updated_at),
    }


def _message_dict(message: Message) -> dict[str, object]:
    citations = (
        select_used_citations(message.content or "", message.citations or [])
        if message.role == "assistant"
        else []
    )
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "citations": citations,
        "tool_calls": message.tool_calls or [],
        "prompt_tokens": message.prompt_tokens,
        "completion_tokens": message.completion_tokens,
        "trace_id": message.trace_id,
        "created_at": _iso(message.created_at),
    }


def _get_owned_conversation(
    conversation_id: int, user: User, db: Session
) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        raise AppError(404, 40401, "会话不存在")
    return conversation


@router.get("", summary="当前用户的会话列表")
def list_sessions(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    include_archived: bool = False,
    status: Literal["ACTIVE", "ARCHIVED"] | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    stmt = select(Conversation).where(Conversation.user_id == current_user.id)
    if status is not None:
        stmt = stmt.where(Conversation.status == status)
    elif not include_archived:
        stmt = stmt.where(Conversation.status == "ACTIVE")

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ok(
        request,
        {
            "items": [_conversation_dict(item) for item in items],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    )


@router.post("", status_code=201, summary="新建会话")
def create_session(
    payload: SessionCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = Conversation(
        user_id=current_user.id,
        title=payload.title or "新会话",
        scene=payload.scene,
        workflow_id=None,
        status="ACTIVE",
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return ok(request, _conversation_dict(conversation), status_code=201)


@router.get("/{conversation_id}", summary="会话详情")
def get_session(
    conversation_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = _get_owned_conversation(conversation_id, current_user, db)
    return ok(request, _conversation_dict(conversation))


@router.patch("/{conversation_id}", summary="重命名会话")
def rename_session(
    conversation_id: int,
    payload: SessionRename,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = _get_owned_conversation(conversation_id, current_user, db)
    conversation.title = payload.title
    db.commit()
    db.refresh(conversation)
    return ok(request, _conversation_dict(conversation))


@router.delete("/{conversation_id}", summary="归档会话")
def archive_session(
    conversation_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = _get_owned_conversation(conversation_id, current_user, db)
    if conversation.status != "ARCHIVED":
        conversation.status = "ARCHIVED"
        db.commit()
        db.refresh(conversation)
    return ok(request, _conversation_dict(conversation))


@router.post("/{conversation_id}/restore", summary="恢复已归档会话")
def restore_session(
    conversation_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = _get_owned_conversation(conversation_id, current_user, db)
    if conversation.status != "ACTIVE":
        conversation.status = "ACTIVE"
        db.commit()
        db.refresh(conversation)
    return ok(request, _conversation_dict(conversation))


@router.get("/{conversation_id}/messages", summary="会话消息（分页）")
def list_messages(
    conversation_id: int,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    conversation = _get_owned_conversation(conversation_id, current_user, db)
    total = (
        db.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.conversation_id == conversation.id)
        )
        or 0
    )
    items = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ok(
        request,
        {
            "items": [_message_dict(item) for item in items],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    )
