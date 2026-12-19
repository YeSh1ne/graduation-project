"""工作流短期记忆、追问检索背景与会话消息持久化。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db import SessionLocal
from app.db.base import utcnow
from app.db.models import Conversation, Message

_HISTORY_CONTENT_CHARS = 1500
_REFERENCE_MARKERS = (
    "那家",
    "这家",
    "该公司",
    "这家公司",
    "这些企业",
    "这些公司",
    "这个行业",
    "这个领域",
    "上面",
    "上述",
    "刚才",
    "前者",
    "后者",
    "第二家",
    "第一家",
    "其中",
    "它们",
    "他们",
)
_ELLIPSIS_QUESTIONS = {
    "继续",
    "继续说说",
    "详细说",
    "详细说说",
    "再介绍",
    "再介绍一下",
    "还有呢",
    "怎么样",
    "如何",
}
_WEAK_FOLLOW_UP_MARKERS = ("怎么样", "如何", "还有", "呢", "那", "也", "再")
_GENERIC_QUERY_PREFIXES = (
    "请介绍一下",
    "请介绍",
    "介绍一下",
    "介绍",
    "请告诉我",
    "告诉我",
    "请分析一下",
    "请分析",
    "分析一下",
    "分析",
    "请查询一下",
    "请查询",
    "查询一下",
    "查询",
    "详细介绍一下",
    "详细说明一下",
)
_RELEVANCE_THRESHOLD = 0.35


def load_short_term_memory(
    conversation_id: int | None,
    *,
    user_id: int,
    max_messages: int = 6,
) -> list[dict[str, str]]:
    """读取属于当前用户的最近若干条非空问答，按时间正序返回。"""
    if conversation_id is None or max_messages <= 0:
        return []
    with SessionLocal() as db:
        previous = db.scalars(
            select(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.conversation_id == conversation_id,
                Conversation.user_id == user_id,
                Message.role.in_(["user", "assistant"]),
                Message.content != "",
            )
            .order_by(Message.id.desc())
            .limit(max_messages)
        ).all()
    return [
        {"role": item.role, "content": item.content[:_HISTORY_CONTENT_CHARS]}
        for item in reversed(previous)
    ]


def _normalized(text: str) -> str:
    return "".join(char.lower() for char in text if char.isalnum())


def _topic_text(text: str) -> str:
    normalized = _normalized(text)
    for prefix in _GENERIC_QUERY_PREFIXES:
        if normalized.startswith(prefix) and len(normalized) > len(prefix):
            return normalized[len(prefix) :]
    return normalized


def _lexical_relevance(message: str, previous_question: str) -> float:
    """排除通用提问前缀，用字符二元组 Dice 系数衡量词面相关性。"""
    current = _topic_text(message)
    previous = _topic_text(previous_question)
    if not current or not previous:
        return 0.0
    if len(current) == 1 or len(previous) == 1:
        return float(current == previous)
    current_pairs = set(zip(current, current[1:]))
    previous_pairs = set(zip(previous, previous[1:]))
    overlap = len(current_pairs & previous_pairs)
    return round(2 * overlap / (len(current_pairs) + len(previous_pairs)), 4)


def build_conversational_context(
    message: str, history: list[dict[str, str]]
) -> dict[str, Any]:
    """仅为相关追问选择历史并拼接检索背景，话题切换时完全隔离旧上下文。"""
    last_user = next(
        (
            item["content"].strip()
            for item in reversed(history)
            if item.get("role") == "user" and item.get("content", "").strip()
        ),
        "",
    )
    if not last_user:
        return {
            "history": [],
            "search_query": message,
            "context_used": False,
            "relevance_score": 0.0,
            "relevance_reason": "no_history",
        }

    normalized = _normalized(message)
    score = _lexical_relevance(message, last_user)
    has_reference = any(marker in message for marker in _REFERENCE_MARKERS)
    is_ellipsis = normalized in _ELLIPSIS_QUESTIONS
    has_follow_up_wording = len(normalized) <= 8 or any(
        marker in message for marker in _WEAK_FOLLOW_UP_MARKERS
    )
    is_related_follow_up = has_reference or is_ellipsis or (
        score >= _RELEVANCE_THRESHOLD and has_follow_up_wording
    )
    if not is_related_follow_up:
        return {
            "history": [],
            "search_query": message,
            "context_used": False,
            "relevance_score": score,
            "relevance_reason": "independent_question",
        }

    reason = "reference" if has_reference or is_ellipsis else "lexical"
    return {
        "history": history,
        "search_query": f"{last_user[:180]} {message}"[:500].strip(),
        "context_used": True,
        "relevance_score": 1.0 if reason == "reference" else score,
        "relevance_reason": reason,
    }


def persist_conversation_turn(
    *,
    conversation_id: int,
    user_id: int,
    workflow_id: str,
    run_id: int,
    message: str,
    answer: str,
    citations: list[dict[str, Any]],
    usage: dict[str, int] | None,
    search_query: str,
    history_count: int,
    trace_id: str | None,
) -> dict[str, int]:
    """将一次成功的工作流问答写入既有会话，并返回消息 ID。"""
    with SessionLocal() as db:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None or conversation.user_id != user_id:
            raise ValueError("会话不存在或不属于当前用户")
        if conversation.status != "ACTIVE":
            raise ValueError("会话已归档，不能写入工作流消息")

        user_message = Message(
            conversation_id=conversation_id,
            role="user",
            content=message,
            citations=[],
            tool_calls=[],
            trace_id=trace_id,
        )
        assistant_message = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=answer,
            citations=citations,
            tool_calls=[
                {
                    "tool": "workflow",
                    "workflow_id": workflow_id,
                    "run_id": run_id,
                    "search_query": search_query,
                    "history_count": history_count,
                }
            ],
            prompt_tokens=(usage or {}).get("prompt_tokens", 0),
            completion_tokens=(usage or {}).get("completion_tokens", 0),
            trace_id=trace_id,
        )
        db.add_all([user_message, assistant_message])
        conversation.workflow_id = conversation.workflow_id or workflow_id
        conversation.updated_at = utcnow()
        db.commit()
        db.refresh(user_message)
        db.refresh(assistant_message)
        return {
            "user_message_id": user_message.id,
            "assistant_message_id": assistant_message.id,
        }
