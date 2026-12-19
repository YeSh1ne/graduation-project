from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.errors import AppError
from app.core.security import create_access_token
from app.db import SessionLocal, init_db
from app.db.models import ToolCall, User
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

    monkeypatch.setattr("app.skills.news_search.search_and_ingest", fake_ingest)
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
        "app.skills.news_search.search_and_ingest",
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
    definition["nodes"][1]["max_retries"] = 1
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
    definition["nodes"][0]["next"] = "has_evidence"
    definition["nodes"][2]["on_true"] = "has_evidence"
    definition["nodes"][2]["on_false"] = "no_evidence"
    # 删除 answer/end 后会形成不可达节点；只需确认定义不会进入执行器。
    with pytest.raises(AppError) as caught:
        parse_definition(definition)
    assert caught.value.code == 40006


def test_workflow_rest_run_and_run_history(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.skills.news_search.search_and_ingest",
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
