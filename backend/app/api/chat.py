"""对话接口（第一版 RAG 垂直切片，SSE 流式返回）。"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.auth import get_current_user
from app.core.rate_limit import enforce_api_rate_limit
from app.core.tracing import get_trace_id
from app.db import SessionLocal
from app.db.base import utcnow
from app.db.models import Conversation, Message, User
from app.rag.prompt import build_rag_messages
from app.rag.orchestrator import retrieve_with_fallback
from app.services.citations import select_used_citations
from app.services.llm_gateway import LLMGateway, LLMServiceError
from app.services.token_ledger import (
    calculate_token_cost,
    llm_call_reserve_tokens,
    release_hold,
    reserve_tokens,
    settle_hold,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["chat"])


class ChatStreamRequest(BaseModel):
    conversation_id: int | None = None
    scene: Literal["BUSINESS_INFO", "CUSTOMER_SERVICE", "AUTO"] = "BUSINESS_INFO"
    message: str = Field(min_length=1, max_length=4000)
    workflow_id: str | None = Field(default=None, max_length=64)
    client_request_id: str | None = Field(default=None, max_length=64)


class ConversationNotFound(Exception):
    pass


class ConversationArchived(Exception):
    pass


@dataclass
class PreparedTurn:
    start: dict[str, Any]
    citations: list[dict[str, Any]]
    messages: list[dict[str, str]]
    assistant_message_id: int
    tool_calls: list[dict[str, Any]]
    hold_id: int


def _prepare_turn(
    payload: ChatStreamRequest,
    trace_id: str,
    question: str,
    user_id: int,
) -> PreparedTurn:
    with SessionLocal() as db:
        conversation: Conversation | None = None
        history: list[dict[str, str]] = []

        if payload.conversation_id is not None:
            conversation = db.get(Conversation, payload.conversation_id)
            if conversation is None or conversation.user_id != user_id:
                raise ConversationNotFound()
            if conversation.status != "ACTIVE":
                raise ConversationArchived()
            previous = db.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.role.in_(["user", "assistant"]),
                    Message.content != "",
                )
                .order_by(Message.id.desc())
                .limit(6)
            ).all()
            history = [
                {"role": item.role, "content": item.content}
                for item in reversed(previous)
            ]

        # 按问题类型与知识库置信度决定直接回答或重新搜索/抓取/入库；
        # 检索失败时不会留下半条对话。
        outcome = retrieve_with_fallback(question)
        chunks = outcome.chunks
        if conversation is None:
            title = question if len(question) <= 40 else f"{question[:40]}…"
            conversation = Conversation(
                user_id=user_id,
                title=title,
                scene=payload.scene,
                workflow_id=payload.workflow_id,
                status="ACTIVE",
            )
            db.add(conversation)
            db.flush()

        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=question,
            citations=[],
            tool_calls=[],
            trace_id=trace_id,
        )
        db.add(user_message)
        db.flush()
        assistant_message = Message(
            conversation_id=conversation.id,
            role="assistant",
            content="",
            citations=[],
            tool_calls=[],
            trace_id=trace_id,
        )
        db.add(assistant_message)
        db.flush()
        conversation.updated_at = utcnow()
        db.commit()

        citations: list[dict[str, Any]] = []
        for index, chunk in enumerate(chunks, start=1):
            citations.append(
                {
                    "index": index,
                    "document_id": chunk.document_id,
                    "chunk_id": chunk.chunk_id,
                    "title": chunk.title,
                    "source": chunk.source,
                    "source_url": chunk.source_url,
                    "publish_time": chunk.publish_time,
                }
            )

        return PreparedTurn(
            start={
                "conversation_id": conversation.id,
                "user_message_id": user_message.id,
                "assistant_message_id": assistant_message.id,
                "trace_id": trace_id,
            },
            citations=citations,
            messages=build_rag_messages(
                question, chunks, history, search_errors=outcome.errors
            ),
            assistant_message_id=assistant_message.id,
            tool_calls=outcome.tool_calls,
            hold_id=0,
        )


def _finalize_hold(
    hold_id: int,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    success: bool,
    provider: str,
    model: str,
) -> None:
    """正常结束按模型倍率折算实际消耗结算；失败且无 usage 时整笔退回预扣。"""
    total = max(0, int(prompt_tokens)) + max(0, int(completion_tokens))
    try:
        if success or total > 0:
            billing = calculate_token_cost(
                prompt_tokens,
                completion_tokens,
                provider=provider,
                model=model,
            )
            settle_hold(hold_id, billing["cost"], note=billing["summary"])
        else:
            release_hold(hold_id)
    except Exception:  # pragma: no cover - 账本异常不应打断已生成内容返回
        logger.exception("Failed to finalize token hold %s", hold_id)


def _sse(event: str, data: dict[str, Any]) -> str:
    return (
        f"event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"
    )


def _save_assistant(
    message_id: int,
    *,
    content: str,
    citations: list[dict[str, Any]],
    prompt_tokens: int,
    completion_tokens: int,
    tool_calls: list[dict[str, Any]] | None = None,
) -> None:
    with SessionLocal() as db:
        message = db.get(Message, message_id)
        if message is None:
            return
        message.content = content
        message.citations = citations
        message.prompt_tokens = prompt_tokens
        message.completion_tokens = completion_tokens
        message.tool_calls = tool_calls or []
        conversation = db.get(Conversation, message.conversation_id)
        if conversation is not None:
            conversation.updated_at = utcnow()
        db.commit()


async def _event_stream(
    turn: PreparedTurn, trace_id: str, gateway: LLMGateway
) -> AsyncIterator[str]:
    yield _sse("start", turn.start)

    answer_parts: list[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    finish_reason = "stop"

    try:
        async for item in gateway.stream_chat(turn.messages):
            if item.type == "token" and item.delta:
                answer_parts.append(item.delta)
                yield _sse("token", {"delta": item.delta})
            elif item.type == "usage":
                prompt_tokens = item.prompt_tokens
                completion_tokens = item.completion_tokens
            elif item.type == "done":
                finish_reason = item.finish_reason or "stop"

        answer = "".join(answer_parts)
        used_citations = select_used_citations(answer, turn.citations)
        _save_assistant(
            turn.assistant_message_id,
            content=answer,
            citations=used_citations,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tool_calls=turn.tool_calls,
        )
        _finalize_hold(
            turn.hold_id,
            prompt_tokens,
            completion_tokens,
            success=True,
            provider=gateway.provider,
            model=gateway.model,
        )
        for citation in used_citations:
            yield _sse("citation", citation)
        yield _sse(
            "usage",
            {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        )
        yield _sse(
            "done",
            {
                "message_id": turn.assistant_message_id,
                "run_id": None,
                "finish_reason": finish_reason,
                "trace_id": trace_id,
            },
        )
    except asyncio.CancelledError:
        # 客户端断开时保留已经生成的半截回答，便于审计/续聊。
        answer = "".join(answer_parts)
        used_citations = select_used_citations(answer, turn.citations)
        _save_assistant(
            turn.assistant_message_id,
            content=answer,
            citations=used_citations,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tool_calls=turn.tool_calls,
        )
        _finalize_hold(
            turn.hold_id,
            prompt_tokens,
            completion_tokens,
            success=False,
            provider=gateway.provider,
            model=gateway.model,
        )
        raise
    except LLMServiceError as exc:
        logger.warning("LLM streaming failed (trace_id=%s): %s", trace_id, exc)
        answer = "".join(answer_parts)
        used_citations = select_used_citations(answer, turn.citations)
        _save_assistant(
            turn.assistant_message_id,
            content=answer,
            citations=used_citations,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tool_calls=turn.tool_calls,
        )
        _finalize_hold(
            turn.hold_id,
            prompt_tokens,
            completion_tokens,
            success=False,
            provider=gateway.provider,
            model=gateway.model,
        )
        for citation in used_citations:
            yield _sse("citation", citation)
        yield _sse(
            "error",
            {
                "code": 50201,
                "message": "模型服务暂时不可用",
                "trace_id": trace_id,
            },
        )
    except Exception:
        logger.exception("Chat stream failed (trace_id=%s)", trace_id)
        answer = "".join(answer_parts)
        used_citations = select_used_citations(answer, turn.citations)
        _save_assistant(
            turn.assistant_message_id,
            content=answer,
            citations=used_citations,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tool_calls=turn.tool_calls,
        )
        _finalize_hold(
            turn.hold_id,
            prompt_tokens,
            completion_tokens,
            success=False,
            provider=gateway.provider,
            model=gateway.model,
        )
        for citation in used_citations:
            yield _sse("citation", citation)
        yield _sse(
            "error",
            {
                "code": 50000,
                "message": "服务内部错误",
                "trace_id": trace_id,
            },
        )


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatStreamRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> Any:
    enforce_api_rate_limit(current_user)
    trace_id = get_trace_id(request)
    question = payload.message.strip()
    if not question:
        return JSONResponse(
            status_code=400,
            content={
                "code": 40001,
                "message": "message 不能为空",
                "data": None,
                "trace_id": trace_id,
            },
        )

    # 进入检索与创建消息前先做额度预扣：余额不足返回 429/42902，不产生任何消息。
    gateway = LLMGateway()
    reserve_amount = await asyncio.to_thread(
        llm_call_reserve_tokens, gateway.provider, gateway.model
    )
    hold = await asyncio.to_thread(
        reserve_tokens,
        current_user.id,
        reserve_amount,
        biz_type="CHAT",
        biz_id=trace_id,
        idempotency_key=f"chat:{trace_id}",
    )

    try:
        turn = await asyncio.to_thread(
            _prepare_turn, payload, trace_id, question, current_user.id
        )
        turn.hold_id = hold["id"]
    except ConversationNotFound:
        await asyncio.to_thread(release_hold, hold["id"])
        return JSONResponse(
            status_code=404,
            content={
                "code": 40401,
                "message": "会话不存在",
                "data": None,
                "trace_id": trace_id,
            },
        )
    except ConversationArchived:
        await asyncio.to_thread(release_hold, hold["id"])
        return JSONResponse(
            status_code=409,
            content={
                "code": 40901,
                "message": "会话已归档，不能继续对话",
                "data": None,
                "trace_id": trace_id,
            },
        )
    except Exception:
        await asyncio.to_thread(release_hold, hold["id"])
        logger.exception("Failed to prepare chat turn (trace_id=%s)", trace_id)
        return JSONResponse(
            status_code=500,
            content={
                "code": 50000,
                "message": "检索或会话初始化失败",
                "data": None,
                "trace_id": trace_id,
            },
        )

    return StreamingResponse(
        _event_stream(turn, trace_id, gateway),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
