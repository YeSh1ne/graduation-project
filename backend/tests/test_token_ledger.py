from __future__ import annotations

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api import chat as chat_api
from app.agent.runtime import _call_llm_json
from app.core.errors import AppError
from app.core.security import create_access_token
from app.db import SessionLocal, init_db
from app.db.models import Message, TokenAccount, TokenHold, TokenLedger, User
from app.main import app
from app.rag.orchestrator import SearchOutcome
from app.services import token_ledger
from app.services.llm_gateway import LLMCompletion, LLMEvent, LLMGateway, LLMServiceError
from app.workflows.engine import _execute_node
from app.core.config import settings

PASSWORD = "test-password-123"


@pytest.fixture
def client() -> TestClient:
    init_db()
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient, prefix: str = "ledger") -> tuple[dict[str, str], int]:
    username = f"{prefix}_{uuid.uuid4().hex[:12]}"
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


def _admin_headers() -> tuple[dict[str, str], int]:
    with SessionLocal() as db:
        user = User(
            username=f"admin_{uuid.uuid4().hex[:12]}",
            password_hash="",
            role="ADMIN",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token(user.id, user.username, user.role)
        return {"Authorization": f"Bearer {token}"}, user.id


def _new_user(prefix: str = "svc") -> User:
    with SessionLocal() as db:
        user = User(
            username=f"{prefix}_{uuid.uuid4().hex[:12]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def _set_balance(user_id: int, amount: int) -> None:
    with SessionLocal() as db:
        account = db.scalar(
            select(TokenAccount).where(TokenAccount.user_id == user_id)
        )
        assert account is not None
        account.balance = amount
        account.frozen = 0
        db.commit()


def test_register_grants_initial_tokens_and_balance_ledger_api(client: TestClient) -> None:
    headers, user_id = _register(client)
    balance = client.get("/api/v1/account/balance", headers=headers)
    assert balance.status_code == 200, balance.text
    data = balance.json()["data"]
    assert data["balance"] == settings.initial_token_grant
    assert data["frozen"] == 0
    assert data["total"] == settings.initial_token_grant

    ledger = client.get("/api/v1/account/ledger", headers=headers)
    assert ledger.status_code == 200
    payload = ledger.json()["data"]
    assert payload["total"] == 1
    entry = payload["items"][0]
    assert entry["biz_type"] == "GRANT"
    assert entry["delta"] == settings.initial_token_grant
    assert entry["balance_after"] == settings.initial_token_grant
    assert entry["user_id"] == user_id
    assert token_ledger.reconcile_account(user_id)["ok"] is True


def test_reserve_settle_release_and_idempotency(client: TestClient) -> None:
    headers, user_id = _register(client)
    start = settings.initial_token_grant

    hold = token_ledger.reserve_tokens(
        user_id, 5000, biz_type="CHAT", biz_id="t1", idempotency_key="hold-1"
    )
    again = token_ledger.reserve_tokens(
        user_id, 5000, biz_type="CHAT", biz_id="t1", idempotency_key="hold-1"
    )
    assert again["id"] == hold["id"]
    mid = token_ledger.get_balance(user_id)
    assert mid["balance"] == start - 5000
    assert mid["frozen"] == 5000

    settled = token_ledger.settle_hold(hold["id"], 1200)
    assert settled["status"] == "SETTLED"
    assert settled["actual_tokens"] == 1200
    after = token_ledger.get_balance(user_id)
    assert after["balance"] == start - 1200
    assert after["frozen"] == 0

    # 重复结算/回滚均幂等，不再改余额。
    assert token_ledger.settle_hold(hold["id"], 9999)["status"] == "SETTLED"
    assert token_ledger.release_hold(hold["id"])["status"] == "SETTLED"
    assert token_ledger.get_balance(user_id)["balance"] == start - 1200

    hold2 = token_ledger.reserve_tokens(
        user_id, 3000, biz_type="CHAT", biz_id="t2", idempotency_key="hold-2"
    )
    released = token_ledger.release_hold(hold2["id"])
    assert released["status"] == "REFUNDED"
    assert token_ledger.get_balance(user_id)["balance"] == start - 1200
    assert token_ledger.get_balance(user_id)["frozen"] == 0
    assert token_ledger.reconcile_account(user_id)["ok"] is True

    # 实际用量超过预扣时从可用余额补扣。
    hold3 = token_ledger.reserve_tokens(
        user_id, 1000, biz_type="CHAT", biz_id="t3", idempotency_key="hold-3"
    )
    token_ledger.settle_hold(hold3["id"], 1600)
    assert token_ledger.get_balance(user_id)["balance"] == start - 1200 - 1600
    assert token_ledger.reconcile_account(user_id)["ok"] is True

    # 同 idempotency_key 不同金额被拒绝。
    with pytest.raises(AppError) as exc:
        token_ledger.reserve_tokens(
            user_id, 6000, biz_type="CHAT", biz_id="t1", idempotency_key="hold-1"
        )
    assert exc.value.code == 40902


def test_insufficient_tokens_rejects_reserve_without_change(client: TestClient) -> None:
    _, user_id = _register(client)
    token_ledger.ensure_account(user_id)
    _set_balance(user_id, 100)
    with SessionLocal() as db:
        # 让流水与余额保持可对账（测试直接改余额后补一条调整流水）。
        db.add(
            TokenLedger(
                user_id=user_id,
                biz_type="GRANT",
                biz_id="test",
                delta=100 - settings.initial_token_grant,
                balance_after=100,
                idempotency_key=f"test-adjust-{user_id}",
                remark="test",
            )
        )
        db.commit()
    with pytest.raises(AppError) as exc:
        token_ledger.reserve_tokens(
            user_id, 5120, biz_type="CHAT", biz_id="x", idempotency_key="too-much"
        )
    assert exc.value.status_code == 429
    assert exc.value.code == 42902
    assert token_ledger.get_balance(user_id)["balance"] == 100
    assert token_ledger.get_balance(user_id)["frozen"] == 0


def test_concurrent_reserve_never_overdraws(client: TestClient) -> None:
    _, user_id = _register(client)
    token_ledger.ensure_account(user_id)
    _set_balance(user_id, 1000)
    with SessionLocal() as db:
        db.add(
            TokenLedger(
                user_id=user_id,
                biz_type="GRANT",
                biz_id="test",
                delta=1000 - settings.initial_token_grant,
                balance_after=1000,
                idempotency_key=f"test-adjust-{user_id}",
                remark="test",
            )
        )
        db.commit()

    def attempt(index: int) -> bool:
        try:
            token_ledger.reserve_tokens(
                user_id,
                300,
                biz_type="CHAT",
                biz_id=f"c{index}",
                idempotency_key=f"concurrent-{user_id}-{index}",
            )
            return True
        except AppError as exc:
            assert exc.code == 42902
            return False

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(12)))

    assert sum(results) == 3
    balance = token_ledger.get_balance(user_id)
    assert balance["balance"] == 100
    assert balance["frozen"] == 900
    with SessionLocal() as db:
        held = db.scalars(
            select(TokenHold).where(
                TokenHold.user_id == user_id, TokenHold.status == "HELD"
            )
        ).all()
        assert len(held) == 3
    reconciled = token_ledger.reconcile_account(user_id)
    assert reconciled["ok"] is True
    assert reconciled["ledger_sum"] == 100
    assert reconciled["active_hold_sum"] == 900


def test_admin_recharge_permissions_idempotency_and_reconcile(client: TestClient) -> None:
    user_headers, user_id = _register(client)
    admin_headers, _ = _admin_headers()
    start = settings.initial_token_grant

    forbidden = client.post(
        "/api/v1/admin/recharge",
        headers=user_headers,
        json={
            "user_id": user_id,
            "amount": 5000,
            "idempotency_key": "recharge-forbidden",
        },
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == 40301

    req = {
        "user_id": user_id,
        "amount": 5000,
        "idempotency_key": "recharge-1",
        "remark": "测试充值",
    }
    first = client.post("/api/v1/admin/recharge", headers=admin_headers, json=req)
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data["idempotent"] is False
    assert data["account"]["balance"] == start + 5000

    second = client.post("/api/v1/admin/recharge", headers=admin_headers, json=req)
    assert second.status_code == 200
    assert second.json()["data"]["idempotent"] is True
    assert second.json()["data"]["account"]["balance"] == start + 5000

    conflict = client.post(
        "/api/v1/admin/recharge",
        headers=admin_headers,
        json={**req, "amount": 6000},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == 40902

    missing = client.post(
        "/api/v1/admin/recharge",
        headers=admin_headers,
        json={**req, "user_id": 999999, "idempotency_key": "missing-user"},
    )
    assert missing.status_code == 404

    accounts = client.get("/api/v1/admin/accounts?page=1&page_size=100", headers=admin_headers)
    assert accounts.status_code == 200
    account_items = accounts.json()["data"]["items"]
    page = 1
    while not any(
        item["user_id"] == user_id and item["balance"] == start + 5000
        for item in account_items
    ):
        page += 1
        page_data = client.get(
            f"/api/v1/admin/accounts?page={page}&page_size=100", headers=admin_headers
        )
        assert page_data.status_code == 200
        batch = page_data.json()["data"]["items"]
        if not batch:
            break
        account_items.extend(batch)
    assert any(
        item["user_id"] == user_id and item["balance"] == start + 5000
        for item in account_items
    )

    admin_ledger = client.get(
        f"/api/v1/admin/ledger?user_id={user_id}", headers=admin_headers
    )
    assert admin_ledger.status_code == 200
    assert admin_ledger.json()["data"]["total"] == 2

    reconcile = client.get(
        f"/api/v1/admin/accounts/{user_id}/reconcile", headers=admin_headers
    )
    assert reconcile.status_code == 200
    assert reconcile.json()["data"]["ok"] is True

    user_ledger = client.get("/api/v1/account/ledger", headers=user_headers)
    assert user_ledger.json()["data"]["total"] == 2


def test_chat_reserves_settles_and_returns_429_when_insufficient(
    client: TestClient, monkeypatch
) -> None:
    headers, user_id = _register(client)
    monkeypatch.setattr(
        chat_api,
        "retrieve_with_fallback",
        lambda question: SearchOutcome(chunks=[], mode="none"),
    )

    async def fake_stream(self, messages):
        yield LLMEvent(type="token", delta="这是回答")
        yield LLMEvent(type="usage", prompt_tokens=40, completion_tokens=25)
        yield LLMEvent(type="done", finish_reason="stop")

    monkeypatch.setattr(LLMGateway, "stream_chat", fake_stream)
    response = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"scene": "BUSINESS_INFO", "message": "测试额度扣减"},
    )
    assert response.status_code == 200, response.text
    assert "event: token" in response.text
    assert "event: done" in response.text

    balance = token_ledger.get_balance(user_id)
    assert balance["balance"] == settings.initial_token_grant - 65
    assert balance["frozen"] == 0
    assert token_ledger.reconcile_account(user_id)["ok"] is True
    ledger = token_ledger.list_ledger(user_id, page_size=10)["items"]
    types = [row["biz_type"] for row in ledger]
    assert "HOLD" in types and "SETTLE" in types

    # 余额不足：429/42902，不创建会话与消息。
    _set_balance(user_id, 10)
    with SessionLocal() as db:
        before_messages = len(db.scalars(select(Message)).all())
    rejected = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"scene": "BUSINESS_INFO", "message": "余额不足应被拒绝"},
    )
    assert rejected.status_code == 429
    assert rejected.json()["code"] == 42902
    assert rejected.json()["data"]["required"] > 10
    with SessionLocal() as db:
        assert len(db.scalars(select(Message)).all()) == before_messages


def test_chat_releases_hold_when_model_fails(client: TestClient, monkeypatch) -> None:
    headers, user_id = _register(client)
    monkeypatch.setattr(
        chat_api,
        "retrieve_with_fallback",
        lambda question: SearchOutcome(chunks=[], mode="none"),
    )

    async def failing_stream(self, messages):
        if False:  # pragma: no cover
            yield LLMEvent(type="token", delta="")
        raise LLMServiceError("mock down")

    monkeypatch.setattr(LLMGateway, "stream_chat", failing_stream)
    response = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"scene": "BUSINESS_INFO", "message": "模型失败回滚"},
    )
    assert response.status_code == 200
    assert "event: error" in response.text
    balance = token_ledger.get_balance(user_id)
    assert balance["balance"] == settings.initial_token_grant
    assert balance["frozen"] == 0
    assert token_ledger.reconcile_account(user_id)["ok"] is True
    latest = token_ledger.list_ledger(user_id, page_size=3)["items"][0]
    assert latest["biz_type"] == "REFUND"


def test_workflow_and_agent_llm_nodes_use_token_ledger(monkeypatch) -> None:
    user = _new_user("wf")
    token_ledger.ensure_account(user.id)
    start = settings.initial_token_grant

    def fake_complete(self, messages):
        return LLMCompletion(
            content="工作流回答[1]",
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
        trace_id="wf-test",
    )
    assert status == "RUNNING"
    assert output["usage"] == {"prompt_tokens": 30, "completion_tokens": 15}
    assert token_ledger.get_balance(user.id)["balance"] == start - 45

    agent_state = {"run_id": 77}
    parsed = _call_llm_json(
        LLMGateway(),
        [{"role": "user", "content": "返回 JSON"}],
        agent_state,
        9999999999.0,
        None,
        user_id=user.id,
    )
    # fake 返回非 JSON，两次后返回 None；两次调用各结算 45，共 90。
    assert parsed is None
    assert agent_state["usage"] == {"prompt_tokens": 60, "completion_tokens": 30}
    assert token_ledger.get_balance(user.id)["balance"] == start - 45 - 90
    assert token_ledger.get_balance(user.id)["frozen"] == 0
    assert token_ledger.reconcile_account(user.id)["ok"] is True


def test_ledger_and_tokens_are_isolated_between_users(client: TestClient) -> None:
    headers_a, user_a = _register(client, "iso")
    headers_b, user_b = _register(client, "iso")
    ledger_a = client.get("/api/v1/account/ledger", headers=headers_a)
    assert ledger_a.status_code == 200
    assert all(item["user_id"] == user_a for item in ledger_a.json()["data"]["items"])
    assert token_ledger.get_balance(user_b)["balance"] == settings.initial_token_grant