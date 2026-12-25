"""可持久化的第一版工作流执行器。"""

from __future__ import annotations

import secrets
from typing import Any

from sqlalchemy import select

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.base import utcnow
from app.db.models import Conversation, Workflow, WorkflowRun, WorkflowVersion
from app.rag.prompt import build_rag_messages, build_subscription_digest_messages
from app.rag.retriever import RetrievedChunk
from app.services.citations import select_used_citations
from app.services.llm_gateway import LLMGateway
from app.services.token_ledger import (
    InsufficientTokensError,
    calculate_token_cost,
    get_balance,
    llm_call_reserve_tokens,
    release_hold,
    reserve_tokens,
    settle_hold,
)
from app.skills.base import SkillContext
from app.skills.registry import invoke_skill
from app.workflows.memory import (
    build_conversational_context,
    load_short_term_memory,
    persist_conversation_turn,
)
from app.workflows.registry import get_workflow_run, run_dict

_MAX_STEPS = 50


def _get_path(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise AppError(500, 50008, "工作流条件读取了不存在的字段", path)
        current = current[part]
    return current


def _render(value: Any, state: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return _get_path(state, value[2:-1])
    if isinstance(value, dict):
        return {key: _render(item, state) for key, item in value.items()}
    if isinstance(value, list):
        return [_render(item, state) for item in value]
    return value


def _condition_target(node: dict[str, Any], state: dict[str, Any]) -> tuple[dict[str, Any], str]:
    actual = _get_path(state, node["field"])
    operator = node.get("operator", "exists")
    expected = node.get("value")
    if operator == "exists":
        matched = bool(actual)
    elif operator == "gt":
        matched = actual > expected
    elif operator == "ge":
        matched = actual >= expected
    elif operator == "eq":
        matched = actual == expected
    elif operator == "ne":
        matched = actual != expected
    else:
        raise AppError(500, 50008, "未知工作流条件运算符", operator)
    target = node["on_true"] if matched else node["on_false"]
    return {"value": actual, "matched": matched, "branch": target}, target


def _chunks_from_skill(output: dict[str, Any]) -> list[RetrievedChunk]:
    rows = output.get("result", {}).get("results", [])
    chunks: list[RetrievedChunk] = []
    for row in rows:
        chunks.append(
            RetrievedChunk(
                chunk_id=row.get("chunk_id"),
                document_id=row.get("document_id"),
                title=str(row.get("title") or "未命名资料"),
                source=str(row.get("source") or "未知来源"),
                source_url=row.get("source_url"),
                publish_time=row.get("publish_time"),
                content=str(row.get("content") or ""),
                score=float(row.get("score") or 0.0),
            )
        )
    return chunks


def _citations(chunks: list[RetrievedChunk]) -> list[dict[str, Any]]:
    return [
        {
            "index": index,
            "document_id": chunk.document_id,
            "chunk_id": chunk.chunk_id,
            "title": chunk.title,
            "source": chunk.source,
            "source_url": chunk.source_url,
            "publish_time": chunk.publish_time,
        }
        for index, chunk in enumerate(chunks, start=1)
    ]


def _execute_node(
    node: dict[str, Any],
    state: dict[str, Any],
    *,
    run_id: int,
    user_id: int,
    role: str,
    trace_id: str | None,
) -> tuple[dict[str, Any], str | None, str]:
    node_type = node["type"]
    if node_type == "start":
        return {}, node["next"], "RUNNING"
    if node_type == "memory":
        history = load_short_term_memory(
            state["input"].get("conversation_id"),
            user_id=user_id,
            max_messages=node["max_messages"],
        )
        context = build_conversational_context(state["input"]["message"], history)
        return (
            {
                "history": history,
                "model_history": context["history"],
                "history_count": len(context["history"]),
                "loaded_history_count": len(history),
                "search_query": context["search_query"],
                "context_used": context["context_used"],
                "relevance_score": context["relevance_score"],
                "relevance_reason": context["relevance_reason"],
            },
            node["next"],
            "RUNNING",
        )
    if node_type == "condition":
        output, target = _condition_target(node, state)
        return output, target, "RUNNING"
    if node_type == "end":
        output = {"answer": node["answer"]} if node.get("answer") else {}
        return output, None, "SUCCEEDED"
    if node_type == "human":
        return {"status": "WAITING_HUMAN"}, None, "WAITING_HUMAN"
    if node_type == "skill":
        output = invoke_skill(
            node["skill_id"],
            _render(node.get("arguments", {}), state),
            SkillContext(
                user_id=user_id,
                role=role,
                trace_id=trace_id,
                run_id=run_id,
            ),
        )
        return output, node["next"], "RUNNING"
    if node_type == "llm":
        source = state["nodes"].get(node["input_from"], {})
        chunks = _chunks_from_skill(source)
        if node["prompt_id"] == "subscription_digest_v1":
            messages = build_subscription_digest_messages(
                state["input"]["message"],
                chunks,
                search_errors=source.get("result", {}).get("errors", []),
            )
        else:
            messages = build_rag_messages(
                state["input"]["message"],
                chunks,
                history=state["nodes"].get("memory", {}).get("model_history", []),
                search_errors=source.get("result", {}).get("errors", []),
            )
        llm = LLMGateway()
        reserve = llm_call_reserve_tokens(llm.provider, llm.model)
        hold = reserve_tokens(
            user_id,
            reserve,
            biz_type="WORKFLOW",
            biz_id=f"workflow:{run_id}:{node['id']}",
            idempotency_key=f"wf:{run_id}:{node['id']}:{secrets.token_hex(4)}",
        )
        try:
            completion = llm.complete_chat(messages)
        except Exception:
            release_hold(hold["id"])
            raise
        billing = calculate_token_cost(
            int(completion.prompt_tokens or 0),
            int(completion.completion_tokens or 0),
            provider=llm.provider,
            model=llm.model,
        )
        settle_hold(hold["id"], billing["cost"], note=billing["summary"])
        citations = select_used_citations(completion.content, _citations(chunks))
        return (
            {
                "answer": completion.content,
                "citations": citations,
                "prompt_id": node["prompt_id"],
                "usage": {
                    "prompt_tokens": completion.prompt_tokens,
                    "completion_tokens": completion.completion_tokens,
                },
                "finish_reason": completion.finish_reason,
            },
            node["next"],
            "RUNNING",
        )
    raise AppError(500, 50008, "不支持的工作流节点类型", node_type)


def _save_run(
    run_id: int,
    state: dict[str, Any],
    status: str,
    *,
    finished: bool = False,
) -> None:
    with SessionLocal() as db:
        run = db.get(WorkflowRun, run_id)
        if run is None:
            return
        run.state = state
        run.status = status
        if finished:
            run.finished_at = utcnow()
        db.commit()


def run_workflow(
    workflow_id: str,
    *,
    message: str,
    user_id: int,
    role: str = "USER",
    conversation_id: int | None = None,
    trace_id: str | None = None,
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行当前启用版本；每个节点后保存状态，异常以 FAILED 返回。"""
    message = message.strip()
    if not message:
        raise AppError(400, 40001, "工作流 message 不能为空")
    with SessionLocal() as db:
        workflow = db.scalar(
            select(Workflow).where(Workflow.workflow_id == workflow_id)
        )
        if workflow is None or not workflow.enabled:
            raise AppError(404, 40406, "工作流不存在或已停用")
        version = db.scalar(
            select(WorkflowVersion).where(
                WorkflowVersion.workflow_id == workflow.id,
                WorkflowVersion.version == workflow.current_version,
            )
        )
        if version is None:
            raise AppError(500, 50007, "工作流当前版本记录缺失")
        if conversation_id is not None:
            conversation = db.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                raise AppError(404, 40401, "会话不存在")
            if conversation.status != "ACTIVE":
                raise AppError(409, 40901, "会话已归档，不能继续对话")
        persist_conversation = bool(version.definition.get("persist_conversation", False))
        # 有 LLM 节点的工作流在创建运行记录前检查一次余额，余额不足直接 429/42902。
        if any(node.get("type") == "llm" for node in version.definition.get("nodes", [])):
            account = get_balance(user_id)
            gateway = LLMGateway()
            required = llm_call_reserve_tokens(gateway.provider, gateway.model)
            if account["balance"] < required:
                raise InsufficientTokensError(
                    balance=account["balance"], required=required
                )
        state: dict[str, Any] = {
            "workflow_id": workflow_id,
            "input": {
                "seen_document_ids": list(
                    (input_data or {}).get("seen_document_ids", [])
                ),
                "lookback_days": (input_data or {}).get("lookback_days", 7),
                **dict(input_data or {}),
                "message": message,
                "conversation_id": conversation_id,
            },
            "current_node": "start",
            "nodes": {},
            "answer": "",
            "citations": [],
            "errors": [],
        }
        run = WorkflowRun(
            workflow_id=workflow.id,
            workflow_version=workflow.current_version,
            conversation_id=conversation_id,
            user_id=user_id,
            status="RUNNING",
            state=state,
            trace_id=trace_id,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        run_id = run.id
        nodes = {node["id"]: node for node in version.definition["nodes"]}
        current = next(
            node["id"] for node in version.definition["nodes"] if node["type"] == "start"
        )

    steps = 0
    while current and steps < _MAX_STEPS:
        steps += 1
        node = nodes[current]
        state["current_node"] = current
        _save_run(run_id, state, "RUNNING")
        max_retries = int(node.get("max_retries", 0))
        for attempt in range(max_retries + 1):
            try:
                output, following, status = _execute_node(
                    node,
                    state,
                    run_id=run_id,
                    user_id=user_id,
                    role=role,
                    trace_id=trace_id,
                )
                record = dict(output)
                record["_status"] = "SUCCEEDED"
                record["_attempts"] = attempt + 1
                state["nodes"][current] = record
                break
            except Exception as exc:
                state["nodes"][current] = {
                    "_status": "RETRYING" if attempt < max_retries else "FAILED",
                    "_attempts": attempt + 1,
                    "error": str(exc)[:2000],
                }
                _save_run(run_id, state, "RUNNING")
                if attempt >= max_retries:
                    state["errors"].append(
                        {"node": current, "error": str(exc)[:2000]}
                    )
                    _save_run(run_id, state, "FAILED", finished=True)
                    return get_workflow_run(run_id, user_id=user_id, admin=True)
        if output.get("answer") is not None:
            state["answer"] = output["answer"]
        if "citations" in output:
            state["citations"] = output["citations"]
        if "usage" in output:
            state["usage"] = output["usage"]
        if status == "WAITING_HUMAN":
            _save_run(run_id, state, status)
            return get_workflow_run(run_id, user_id=user_id, admin=True)
        if status == "SUCCEEDED":
            state["current_node"] = current
            if persist_conversation and conversation_id is not None:
                memory = state["nodes"].get("memory", {})
                try:
                    state["conversation_messages"] = persist_conversation_turn(
                        conversation_id=conversation_id,
                        user_id=user_id,
                        workflow_id=workflow_id,
                        run_id=run_id,
                        message=message,
                        answer=state["answer"],
                        citations=state["citations"],
                        usage=state.get("usage"),
                        search_query=memory.get("search_query", message),
                        history_count=memory.get("history_count", 0),
                        trace_id=trace_id,
                    )
                except Exception as exc:
                    state["errors"].append(
                        {"node": "conversation_persist", "error": str(exc)[:2000]}
                    )
                    _save_run(run_id, state, "FAILED", finished=True)
                    return get_workflow_run(run_id, user_id=user_id, admin=True)
            _save_run(run_id, state, status, finished=True)
            return get_workflow_run(run_id, user_id=user_id, admin=True)
        current = following

    state["errors"].append({"node": current, "error": "超过最大工作流步数或缺少结束节点"})
    _save_run(run_id, state, "FAILED", finished=True)
    return get_workflow_run(run_id, user_id=user_id, admin=True)
