from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.errors import AppError
from app.db import SessionLocal, init_db
from app.db.models import Conversation, Message, ToolCall, User
from app.main import app
from app.rag.orchestrator import SearchOutcome
from app.rag.retriever import RetrievedChunk
from app.services.llm_gateway import LLMCompletion, LLMGateway
from app.skills.registry import register_configured_skills
from app.workflows.engine import run_workflow
from app.workflows.registry import (
    get_workflow,
    get_workflow_run,
    parse_definition,
    register_configured_workflows,
    register_definition,
)

DEFINITION = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "workflows"
    / "definitions"
    / "business_news.json"
)


@pytest.fixture(autouse=True)
def configured_workflows():
    init_db()
    register_configured_skills()
    register_configured_workflows()


@pytest.fixture
def user() -> User:
    with SessionLocal() as db:
        row = User(
            username=f"workflow_{uuid.uuid4().hex[:12]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row


def _conversation(
    user_id: int,
    messages: list[tuple[str, str]] | None = None,
    *,
    status: str = "ACTIVE",
) -> int:
    with SessionLocal() as db:
        conversation = Conversation(
            user_id=user_id,
            title="商业资讯测试会话",
            scene="BUSINESS_INFO",
            status=status,
        )
        db.add(conversation)
        db.flush()
        for role, content in messages or []:
            db.add(
                Message(
                    conversation_id=conversation.id,
                    role=role,
                    content=content,
                )
            )
        db.commit()
        return conversation.id


def _chunk() -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=101,
        document_id=10,
        title="人工智能融资资讯",
        source="离线商业资讯",
        source_url="https://example.com/ai-funding",
        publish_time="2026-12-19T00:00:00+08:00",
        content="某人工智能企业完成新一轮融资。",
        score=0.91,
    )


def _outcome(with_evidence: bool = True) -> SearchOutcome:
    return SearchOutcome(
        chunks=[_chunk()] if with_evidence else [],
        mode="web" if with_evidence else "none",
        search_results=1,
        ingested_documents=1 if with_evidence else 0,
        errors=[] if with_evidence else ["搜索暂时失败"],
    )


def _mock_llm(monkeypatch, content: str = "某企业完成融资。[1]") -> None:
    monkeypatch.setattr(
        LLMGateway,
        "complete_chat",
        lambda self, messages: LLMCompletion(
            content=content,
            prompt_tokens=20,
            completion_tokens=8,
        ),
    )


def test_business_news_workflow_ingests_answers_and_links_audit(monkeypatch, user) -> None:
    captured = {}

    def fake_ingest(query, max_pages=3):
        captured["query"] = query
        captured["max_pages"] = max_pages
        return _outcome()

    monkeypatch.setattr("app.skills.packages.news_search.scripts.adapter.search_and_ingest", fake_ingest)
    _mock_llm(monkeypatch)

    result = run_workflow(
        "business_news",
        message="最近人工智能融资事件",
        user_id=user.id,
        trace_id="workflow-trace",
    )

    assert result["status"] == "SUCCEEDED"
    assert result["workflow_id"] == "business_news"
    assert result["state"]["answer"] == "某企业完成融资。[1]"
    assert result["state"]["citations"][0]["title"] == "人工智能融资资讯"
    assert result["state"]["nodes"]["answer"]["usage"]["prompt_tokens"] == 20
    assert result["state"]["nodes"]["memory"]["history_count"] == 0
    assert result["state"]["nodes"]["memory"]["context_used"] is False
    assert captured == {"query": "最近人工智能融资事件", "max_pages": 3}

    with SessionLocal() as db:
        call = db.scalar(
            select(ToolCall).where(ToolCall.run_id == result["run_id"])
        )
        assert call is not None
        assert call.skill_id == "news_search"
        assert call.args_json["ingest"] is True
        assert call.trace_id == "workflow-trace"


def test_business_news_without_evidence_skips_llm(monkeypatch, user) -> None:
    monkeypatch.setattr(
        "app.skills.packages.news_search.scripts.adapter.search_and_ingest",
        lambda *args, **kwargs: _outcome(False),
    )
    monkeypatch.setattr(
        LLMGateway,
        "complete_chat",
        lambda *args: (_ for _ in ()).throw(AssertionError("无证据不应调用模型")),
    )

    result = run_workflow(
        "business_news", message="没有证据的查询", user_id=user.id
    )

    assert result["status"] == "SUCCEEDED"
    assert result["state"]["current_node"] == "no_evidence"
    assert "没有取得足够" in result["state"]["answer"]
    assert result["state"]["citations"] == []
    assert result["finished_at"] is not None


def test_workflow_failure_is_persisted_and_owner_isolated(monkeypatch, user) -> None:
    monkeypatch.setattr(
        "app.workflows.engine.invoke_skill",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AppError(500, 50006, "离线模拟 Skill 失败")
        ),
    )
    result = run_workflow("business_news", message="测试失败", user_id=user.id)

    assert result["status"] == "FAILED"
    assert result["state"]["nodes"]["retrieve"]["_status"] == "FAILED"
    assert result["state"]["errors"][0]["node"] == "retrieve"
    with pytest.raises(AppError) as caught:
        get_workflow_run(result["run_id"], user_id=user.id + 10000)
    assert caught.value.status_code == 404


def test_workflow_retries_only_when_configured(monkeypatch, user) -> None:
    definition = json.loads(DEFINITION.read_text(encoding="utf-8"))
    definition["workflow_id"] = "retry_test"
    nodes = {node["id"]: node for node in definition["nodes"]}
    nodes["retrieve"]["max_retries"] = 1
    register_definition(definition)
    attempts = []

    def flaky_skill(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise AppError(500, 50006, "第一次失败")
        return {
            "skill_id": "news_search",
            "version": "1.0.0",
            "status": "OK",
            "latency_ms": 1,
            "result": _outcome(False).__dict__,
        }

    # 第二次直接走无证据分支，重点是验证节点重试次数和持久化状态。
    monkeypatch.setattr("app.workflows.engine.invoke_skill", flaky_skill)
    monkeypatch.setattr(
        "app.workflows.engine._chunks_from_skill", lambda output: []
    )
    monkeypatch.setattr(
        "app.workflows.engine._condition_target",
        lambda node, state: ({"matched": False}, "no_evidence"),
    )

    result = run_workflow("retry_test", message="测试重试", user_id=user.id)

    assert result["status"] == "SUCCEEDED"
    assert len(attempts) == 2
    assert result["state"]["nodes"]["retrieve"]["_attempts"] == 2


def test_workflow_definition_rejects_cycle() -> None:
    definition = json.loads(DEFINITION.read_text(encoding="utf-8"))
    nodes = {node["id"]: node for node in definition["nodes"]}
    nodes["start"]["next"] = "has_evidence"
    nodes["has_evidence"]["on_true"] = "has_evidence"
    nodes["has_evidence"]["on_false"] = "no_evidence"
    # 删除 answer/end 后会形成不可达节点；只需确认定义不会进入执行器。
    with pytest.raises(AppError) as caught:
        parse_definition(definition)
    assert caught.value.code == 40006


@pytest.mark.parametrize(
    ("follow_up", "reason"),
    [
        ("这家公司最近有哪些融资动态？", "reference"),
        ("宁德时代呢", "lexical"),
    ],
)
def test_related_follow_up_uses_history_and_persists_turn(
    monkeypatch, user, follow_up, reason
) -> None:
    conversation_id = _conversation(
        user.id,
        [
            ("user", "介绍一下宁德时代"),
            ("assistant", "宁德时代是一家新能源科技企业。"),
        ],
    )
    captured = {}

    def fake_ingest(query, max_pages=3):
        captured["query"] = query
        return _outcome()

    def fake_llm(self, messages):
        captured["messages"] = messages
        return LLMCompletion(content="这是追问回答。[1]", prompt_tokens=30, completion_tokens=9)

    monkeypatch.setattr("app.skills.packages.news_search.scripts.adapter.search_and_ingest", fake_ingest)
    monkeypatch.setattr(LLMGateway, "complete_chat", fake_llm)

    result = run_workflow(
        "business_news",
        message=follow_up,
        user_id=user.id,
        conversation_id=conversation_id,
        trace_id="memory-trace",
    )

    assert result["status"] == "SUCCEEDED"
    memory = result["state"]["nodes"]["memory"]
    assert memory["history_count"] == 2
    assert memory["loaded_history_count"] == 2
    assert memory["context_used"] is True
    assert memory["relevance_reason"] == reason
    assert captured["query"] == f"介绍一下宁德时代 {follow_up}"
    assert [item["role"] for item in captured["messages"]] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert captured["messages"][1]["content"] == "介绍一下宁德时代"
    assert captured["messages"][-1]["content"] == follow_up

    with SessionLocal() as db:
        rows = db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id)
        ).all()
        assert len(rows) == 4
        assert rows[-2].content == follow_up
        assert rows[-1].content == "这是追问回答。[1]"
        assert rows[-1].prompt_tokens == 30
        assert rows[-1].tool_calls[0]["run_id"] == result["run_id"]
        assert rows[-1].tool_calls[0]["search_query"] == captured["query"]
        assert rows[-1].trace_id == "memory-trace"
        assert result["state"]["conversation_messages"] == {
            "user_message_id": rows[-2].id,
            "assistant_message_id": rows[-1].id,
        }


@pytest.mark.parametrize("question", ["百度最新财报说了什么", "请介绍一下百度"])
def test_unrelated_new_question_does_not_reuse_history(
    monkeypatch, user, question
) -> None:
    conversation_id = _conversation(
        user.id,
        [
            ("user", "介绍一下宁德时代"),
            ("assistant", "宁德时代是一家新能源科技企业。"),
        ],
    )
    captured = {}

    def fake_ingest(query, max_pages=3):
        captured["query"] = query
        return _outcome()

    def fake_llm(self, messages):
        captured["messages"] = messages
        return LLMCompletion(content="这是百度的新回答。[1]")

    monkeypatch.setattr("app.skills.packages.news_search.scripts.adapter.search_and_ingest", fake_ingest)
    monkeypatch.setattr(LLMGateway, "complete_chat", fake_llm)

    result = run_workflow(
        "business_news",
        message=question,
        user_id=user.id,
        conversation_id=conversation_id,
    )

    assert result["status"] == "SUCCEEDED"
    memory = result["state"]["nodes"]["memory"]
    assert memory["loaded_history_count"] == 2
    assert memory["history_count"] == 0
    assert memory["model_history"] == []
    assert memory["context_used"] is False
    assert memory["relevance_reason"] == "independent_question"
    assert captured["query"] == question
    assert [item["role"] for item in captured["messages"]] == ["system", "user"]
    assert captured["messages"][-1]["content"] == question


def test_memory_loads_only_latest_six_messages_in_order(monkeypatch, user) -> None:
    previous = []
    for index in range(1, 5):
        previous.extend([("user", f"问题{index}"), ("assistant", f"回答{index}")])
    conversation_id = _conversation(user.id, previous)
    monkeypatch.setattr(
        "app.skills.packages.news_search.scripts.adapter.search_and_ingest",
        lambda *args, **kwargs: _outcome(False),
    )

    result = run_workflow(
        "business_news",
        message="请提供宏观经济最新政策",
        user_id=user.id,
        conversation_id=conversation_id,
    )

    assert result["status"] == "SUCCEEDED"
    memory = result["state"]["nodes"]["memory"]
    assert memory["loaded_history_count"] == 6
    assert [item["content"] for item in memory["history"]] == [
        "问题2",
        "回答2",
        "问题3",
        "回答3",
        "问题4",
        "回答4",
    ]
    assert result["state"]["current_node"] == "no_evidence"
    with SessionLocal() as db:
        count = db.scalars(
            select(Message).where(Message.conversation_id == conversation_id)
        ).all()
        assert len(count) == 10


def test_workflow_rejects_archived_and_other_users_conversations(user) -> None:
    archived_id = _conversation(user.id, status="ARCHIVED")
    with pytest.raises(AppError) as archived:
        run_workflow(
            "business_news",
            message="归档会话不应运行",
            user_id=user.id,
            conversation_id=archived_id,
        )
    assert archived.value.status_code == 409
    assert archived.value.code == 40901

    owned_id = _conversation(user.id)
    with pytest.raises(AppError) as other_user:
        run_workflow(
            "business_news",
            message="越权会话不应运行",
            user_id=user.id + 10000,
            conversation_id=owned_id,
        )
    assert other_user.value.status_code == 404
    assert other_user.value.code == 40401


def test_workflow_rest_run_and_run_history(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.skills.packages.news_search.scripts.adapter.search_and_ingest",
        lambda *args, **kwargs: _outcome(),
    )
    _mock_llm(monkeypatch)

    with TestClient(app) as client:
        username = f"workflow_api_{uuid.uuid4().hex[:10]}"
        client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": "test-password-123"},
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "test-password-123"},
        )
        headers = {
            "Authorization": f"Bearer {login.json()['data']['access_token']}"
        }

        listing = client.get("/api/v1/workflows", headers=headers)
        assert listing.status_code == 200, listing.text
        assert listing.json()["data"]["items"][0]["workflow_id"] == "business_news"

        response = client.post(
            "/api/v1/workflows/business_news/run",
            headers=headers,
            json={"message": "最近人工智能融资事件"},
        )
        assert response.status_code == 200, response.text
        run = response.json()["data"]
        assert run["status"] == "SUCCEEDED"

        history = client.get("/api/v1/workflow-runs", headers=headers)
        assert history.status_code == 200
        assert history.json()["data"]["items"][0]["run_id"] == run["run_id"]
        detail = client.get(f"/api/v1/workflow-runs/{run['run_id']}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["data"]["state"]["answer"] == "某企业完成融资。[1]"
