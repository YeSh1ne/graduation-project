from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agent.runtime import _call_llm_json
from app.api import chat as chat_api
from app.core.config import settings
from app.core.security import create_access_token
from app.db import SessionLocal, init_db
from app.db.models import TokenHold, User
from app.main import app
from app.rag.orchestrator import SearchOutcome
from app.services import model_configs, token_ledger
from app.services.llm_gateway import LLMCompletion, LLMEvent, LLMGateway
from app.workflows.engine import _execute_node

PASSWORD = "test-password-123"


@pytest.fixture
def client() -> TestClient:
    init_db()
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient) -> tuple[dict[str, str], int]:
    username = f"pricing_{uuid.uuid4().hex[:12]}"
    response = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    data = login.json()["data"]
    return {"Authorization": f"Bearer {data['access_token']}"}, int(data["user"]["id"])


def _admin_headers() -> dict[str, str]:
    with SessionLocal() as db:
        user = User(
            username=f"pricing_admin_{uuid.uuid4().hex[:8]}",
            password_hash="",
            role="ADMIN",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token(user.id, user.username, user.role)
        return {"Authorization": f"Bearer {token}"}


def _new_user() -> User:
    with SessionLocal() as db:
        user = User(
            username=f"pricing_svc_{uuid.uuid4().hex[:10]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def _point_external_model(monkeypatch, model_name: str) -> None:
    monkeypatch.setattr(settings, "llm_provider", "external")
    monkeypatch.setattr(settings, "external_llm_base_url", "http://fake.local/v1")
    monkeypatch.setattr(settings, "external_llm_model", model_name)


def test_model_config_admin_api_and_active_pricing(
    client: TestClient, monkeypatch
) -> None:
    user_headers, _ = _register(client)
    admin_headers = _admin_headers()
    model_name = f"priced-{uuid.uuid4().hex[:10]}"
    _point_external_model(monkeypatch, model_name)

    forbidden = client.get("/api/v1/admin/models", headers=user_headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == 40301

    initial = client.get("/api/v1/admin/models", headers=admin_headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["data"]["active"]["provider"] == "external"
    assert initial.json()["data"]["active"]["model"] == model_name
    assert initial.json()["data"]["active"]["pricing_source"] == "default"
    assert initial.json()["data"]["active"]["input_multiplier"] == 1.0

    payload = {
        "provider": "external",
        "model_name": model_name,
        "display_name": "测试外部模型",
        "input_multiplier": 2.0,
        "output_multiplier": 3.0,
        "enabled": True,
        "remark": "旗舰模型倍率",
    }
    created = client.post(
        "/api/v1/admin/models", headers=admin_headers, json=payload
    )
    assert created.status_code == 200, created.text
    item = created.json()["data"]
    assert item["input_multiplier"] == 2.0
    assert item["output_multiplier"] == 3.0
    assert item["is_active"] is True

    duplicate = client.post(
        "/api/v1/admin/models", headers=admin_headers, json=payload
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == 40905

    invalid = client.post(
        "/api/v1/admin/models",
        headers=admin_headers,
        json={**payload, "model_name": "negative-price", "input_multiplier": -1},
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == 40001

    listed = client.get("/api/v1/admin/models", headers=admin_headers)
    assert listed.status_code == 200
    listed_data = listed.json()["data"]
    assert listed_data["active"]["pricing_source"] == "config"
    assert listed_data["active"]["input_multiplier"] == 2.0
    assert listed_data["active"]["output_multiplier"] == 3.0
    assert any(row["id"] == item["id"] for row in listed_data["items"])

    updated = client.put(
        f"/api/v1/admin/models/{item['id']}",
        headers=admin_headers,
        json={**payload, "input_multiplier": 1.5, "output_multiplier": 2.5},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["input_multiplier"] == 1.5
    assert updated.json()["data"]["output_multiplier"] == 2.5

    disabled = client.put(
        f"/api/v1/admin/models/{item['id']}",
        headers=admin_headers,
        json={**payload, "enabled": False},
    )
    assert disabled.status_code == 200
    fallback = client.get("/api/v1/admin/models", headers=admin_headers)
    assert fallback.json()["data"]["active"]["pricing_source"] == "default"
    assert fallback.json()["data"]["active"]["input_multiplier"] == 1.0

    deleted = client.delete(
        f"/api/v1/admin/models/{item['id']}", headers=admin_headers
    )
    assert deleted.status_code == 200
    missing = client.delete(
        f"/api/v1/admin/models/{item['id']}", headers=admin_headers
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == 40411


def test_reserve_and_cost_calculation_follow_model_multipliers() -> None:
    model_name = f"price-calc-{uuid.uuid4().hex[:8]}"
    config = model_configs.create_model_config(
        provider="external",
        model_name=model_name,
        input_multiplier=2.0,
        output_multiplier=4.0,
        enabled=True,
    )
    try:
        expected_reserve = int(settings.llm_num_ctx) * 2 + int(
            settings.llm_max_tokens
        ) * 4
        assert (
            token_ledger.llm_call_reserve_tokens("external", model_name)
            == expected_reserve
        )
        billing = token_ledger.calculate_token_cost(
            100, 50, provider="external", model=model_name
        )
        assert billing["cost"] == 400
        assert billing["pricing_source"] == "config"
        assert "100×2.0000 + 50×4.0000 = 400" in billing["summary"]
        # 未配置的模型回退 1:1，与原有账本口径一致。
        fallback = token_ledger.calculate_token_cost(
            100, 50, provider="external", model="not-configured-model"
        )
        assert fallback["cost"] == 150
        assert fallback["pricing_source"] == "default"
    finally:
        model_configs.delete_model_config(config["id"])


def test_chat_stream_settles_with_model_multipliers(
    client: TestClient, monkeypatch
) -> None:
    model_name = f"price-chat-{uuid.uuid4().hex[:8]}"
    _point_external_model(monkeypatch, model_name)
    config = model_configs.create_model_config(
        provider="external",
        model_name=model_name,
        input_multiplier=2.0,
        output_multiplier=3.0,
        enabled=True,
    )
    try:
        headers, user_id = _register(client)
        monkeypatch.setattr(
            chat_api,
            "retrieve_with_fallback",
            lambda question: SearchOutcome(chunks=[], mode="none"),
        )

        async def fake_stream(self, messages):
            yield LLMEvent(type="token", delta="按倍率计费")
            yield LLMEvent(type="usage", prompt_tokens=40, completion_tokens=25)
            yield LLMEvent(type="done", finish_reason="stop")

        monkeypatch.setattr(LLMGateway, "stream_chat", fake_stream)
        assert token_ledger.llm_call_reserve_tokens("external", model_name) == 11264
        response = client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={"scene": "BUSINESS_INFO", "message": "模型倍率计费测试"},
        )
        assert response.status_code == 200, response.text
        assert "event: done" in response.text

        expected_cost = 40 * 2 + 25 * 3
        assert token_ledger.get_balance(user_id)["balance"] == (
            settings.initial_token_grant - expected_cost
        )
        assert token_ledger.get_balance(user_id)["frozen"] == 0
        assert token_ledger.reconcile_account(user_id)["ok"] is True
        ledger = token_ledger.list_ledger(user_id, page_size=10)["items"]
        settle_entry = next(row for row in ledger if row["biz_type"] == "SETTLE")
        assert "40×2.0000 + 25×3.0000 = 155" in settle_entry["remark"]
        with SessionLocal() as db:
            hold = db.scalar(
                select(TokenHold)
                .where(TokenHold.user_id == user_id)
                .order_by(TokenHold.id.desc())
            )
            assert hold is not None
            assert hold.status == "SETTLED"
            assert hold.actual_tokens == expected_cost
    finally:
        model_configs.delete_model_config(config["id"])


def test_workflow_and_agent_llm_calls_use_model_multipliers(monkeypatch) -> None:
    model_name = f"price-agent-{uuid.uuid4().hex[:8]}"
    _point_external_model(monkeypatch, model_name)
    config = model_configs.create_model_config(
        provider="external",
        model_name=model_name,
        input_multiplier=2.0,
        output_multiplier=3.0,
        enabled=True,
    )
    user = _new_user()
    token_ledger.ensure_account(user.id)
    start = settings.initial_token_grant
    try:

        def fake_complete(self, messages):
            return LLMCompletion(
                content="倍率回答[1]",
                prompt_tokens=30,
                completion_tokens=15,
            )

        monkeypatch.setattr(LLMGateway, "complete_chat", fake_complete)
        node = {
            "type": "llm",
            "id": "answer",
            "input_from": "search",
            "prompt_id": "rag_v1",
            "next": "end",
        }
        state = {
            "input": {"message": "测试问题"},
            "nodes": {
                "search": {
                    "result": {
                        "results": [
                            {
                                "chunk_id": 1,
                                "document_id": 1,
                                "title": "资料",
                                "source": "测试",
                                "content": "某公司完成融资。",
                                "score": 0.9,
                            }
                        ],
                        "errors": [],
                    }
                }
            },
        }
        output, _, status = _execute_node(
            node,
            state,
            run_id=1,
            user_id=user.id,
            role="USER",
            trace_id="wf-pricing",
        )
        assert status == "RUNNING"
        assert output["usage"] == {"prompt_tokens": 30, "completion_tokens": 15}
        assert token_ledger.get_balance(user.id)["balance"] == start - 105

        agent_state = {"run_id": 77}
        parsed = _call_llm_json(
            LLMGateway(),
            [{"role": "user", "content": "返回 JSON"}],
            agent_state,
            9999999999.0,
            None,
            user_id=user.id,
        )
        assert parsed is None
        assert agent_state["usage"] == {"prompt_tokens": 60, "completion_tokens": 30}
        assert token_ledger.get_balance(user.id)["balance"] == start - 105 - 210
        assert token_ledger.get_balance(user.id)["frozen"] == 0
        assert token_ledger.reconcile_account(user.id)["ok"] is True
    finally:
        model_configs.delete_model_config(config["id"])