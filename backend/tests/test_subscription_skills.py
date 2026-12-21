from __future__ import annotations

import json
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.errors import AppError
from app.db import SessionLocal, init_db
from app.db.models import Delivery, Subscription, SubscriptionRun, User
from app.main import app
from app.mcp_server.server import skill_invoke as mcp_skill_invoke
from app.mcp_server.server import skill_list as mcp_skill_list
from app.services.notifications import NotificationError
from app.services.subscriptions import create_subscription, execute_subscription
from app.skills.base import SkillContext
from app.skills.registry import (
    invoke_skill,
    list_skill_calls,
    register_configured_skills,
)
from app.workflows.registry import register_configured_workflows

WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/test-push-token-9876"
SECRET = "push-signing-secret"


@pytest.fixture(autouse=True)
def configured_runtime():
    init_db()
    register_configured_skills()
    register_configured_workflows()


def _user(prefix: str = "push_skill") -> User:
    with SessionLocal() as db:
        row = User(
            username=f"{prefix}_{uuid.uuid4().hex[:12]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row


def _context(user: User) -> SkillContext:
    return SkillContext(user_id=user.id, role="USER", trace_id="p1-skill-test")


def _create_sub(user: User, *, enabled: bool = False, name: str = "政策资讯监测") -> int:
    return create_subscription(
        user=user,
        name=name,
        query="新能源汽车政策最新变化",
        schedule_type="interval",
        schedule_expr="1h",
        timezone_name="Asia/Shanghai",
        delivery_channel="feishu",
        delivery_config={"webhook": WEBHOOK, "secret": SECRET},
        enabled=enabled,
    )


def _workflow_result(*, with_evidence: bool = True) -> dict:
    return {
        "run_id": 10002,
        "status": "SUCCEEDED",
        "state": {
            "answer": "本次有一条新增规则。[1]" if with_evidence else "本次没有新增。",
            "citations": [
                {
                    "index": 1,
                    "title": "政策更新",
                    "source": "离线测试",
                    "source_url": "https://example.com/policy",
                    "publish_time": "2026-12-18T10:00:00+08:00",
                }
            ]
            if with_evidence
            else [],
            "nodes": {
                "retrieve": {
                    "result": {
                        "count": 1 if with_evidence else 0,
                        "document_ids": [10, 11] if with_evidence else [],
                    }
                }
            },
        },
    }


def _failing_delivery(monkeypatch, user: User) -> tuple[int, int, list[int]]:
    """通过真实执行链路制造一条 FAILED 投递，返回 (subscription_id, delivery_id, workflow_calls)。"""
    subscription_id = _create_sub(user)
    workflow_calls: list[int] = []

    def fake_workflow(*args, **kwargs):
        workflow_calls.append(1)
        return _workflow_result()

    def failing_send(*args, **kwargs):
        raise NotificationError("模拟飞书失败")

    monkeypatch.setattr("app.services.subscriptions.run_workflow", fake_workflow)
    monkeypatch.setattr("app.services.subscriptions.send_feishu", failing_send)
    failed = execute_subscription(subscription_id, user_id=user.id)
    assert failed["status"] == "DELIVERY_FAILED"
    return subscription_id, failed["delivery"]["delivery_id"], workflow_calls


def test_subscription_manage_list_get_only_self_and_masked() -> None:
    owner = _user()
    other = _user()
    subscription_id = _create_sub(owner, name="本人的订阅")

    listed = invoke_skill("subscription_manage", {"action": "list"}, _context(owner))
    data = listed["result"]
    assert data["status"] == "OK"
    assert [item["subscription_id"] for item in data["subscriptions"]] == [subscription_id]
    assert data["subscriptions"][0]["delivery_target"].endswith("****9876")
    serialized = json.dumps(data, ensure_ascii=False)
    assert WEBHOOK not in serialized
    assert SECRET not in serialized

    detail = invoke_skill(
        "subscription_manage",
        {"action": "get", "subscription_id": subscription_id},
        _context(owner),
    )
    assert detail["result"]["status"] == "OK"
    assert detail["result"]["subscription"]["name"] == "本人的订阅"

    denied = invoke_skill(
        "subscription_manage",
        {"action": "get", "subscription_id": subscription_id},
        _context(other),
    )
    assert denied["result"]["status"] == "NOT_FOUND"
    other_list = invoke_skill("subscription_manage", {"action": "list"}, _context(other))
    assert other_list["result"]["subscriptions"] == []


def test_create_copies_delivery_and_hides_secrets() -> None:
    user = _user()
    source_id = _create_sub(user, name="来源订阅")
    created = invoke_skill(
        "subscription_manage",
        {
            "action": "create",
            "name": "AI 政策日报",
            "query": "人工智能 政策 最新消息",
            "schedule_type": "interval",
            "schedule_expr": "1d",
            "timezone": "Asia/Shanghai",
            "lookback_days": 3,
            "copy_delivery_from_subscription_id": source_id,
            "request_key": "create-ai-policy-001",
            "confirm": True,
        },
        _context(user),
    )
    data = created["result"]
    assert data["status"] == "OK", data["message"]
    assert data["subscription"]["name"] == "AI 政策日报"
    assert data["subscription"]["lookback_days"] == 3
    assert data["subscription"]["next_run_at"] is not None
    assert data["subscription"]["delivery_target"].endswith("****9876")
    new_id = data["subscription"]["subscription_id"]
    with SessionLocal() as db:
        source = db.get(Subscription, source_id)
        row = db.get(Subscription, new_id)
        assert row is not None
        assert row.delivery_config_ciphertext == source.delivery_config_ciphertext
    serialized = json.dumps(
        {"result": data, "audit": list_skill_calls("subscription_manage", limit=1)},
        ensure_ascii=False,
    )
    assert WEBHOOK not in serialized
    assert SECRET not in serialized


def test_create_without_delivery_target_returns_need_target() -> None:
    user = _user()
    result = invoke_skill(
        "subscription_manage",
        {
            "action": "create",
            "name": "无目标订阅",
            "query": "半导体 行业 动态",
            "schedule_type": "interval",
            "schedule_expr": "1d",
            "confirm": True,
        },
        _context(user),
    )
    assert result["result"]["status"] == "NEED_DELIVERY_TARGET"
    with SessionLocal() as db:
        rows = db.query(Subscription).filter(Subscription.user_id == user.id).all()
        assert rows == []


def test_create_copy_from_other_user_rejected() -> None:
    owner = _user()
    other = _user()
    source_id = _create_sub(owner)
    result = invoke_skill(
        "subscription_manage",
        {
            "action": "create",
            "name": "越权订阅",
            "query": "人工智能 行业 动态",
            "schedule_type": "interval",
            "schedule_expr": "1d",
            "copy_delivery_from_subscription_id": source_id,
            "confirm": True,
        },
        _context(other),
    )
    assert result["result"]["status"] == "NOT_FOUND"
    with SessionLocal() as db:
        assert db.query(Subscription).filter(Subscription.user_id == other.id).count() == 0


def test_create_request_key_is_idempotent() -> None:
    user = _user()
    source_id = _create_sub(user)
    payload = {
        "action": "create",
        "name": "重复请求订阅",
        "query": "零售 行业 动态",
        "schedule_type": "interval",
        "schedule_expr": "1h",
        "copy_delivery_from_subscription_id": source_id,
        "request_key": "create-retail-001",
        "confirm": True,
    }
    first = invoke_skill("subscription_manage", payload, _context(user))["result"]
    second = invoke_skill("subscription_manage", payload, _context(user))["result"]
    assert first["status"] == "OK" and second["status"] == "OK"
    assert (
        first["subscription"]["subscription_id"]
        == second["subscription"]["subscription_id"]
    )
    with SessionLocal() as db:
        rows = (
            db.query(Subscription)
            .filter(
                Subscription.user_id == user.id,
                Subscription.request_key == "create-retail-001",
            )
            .all()
        )
        assert len(rows) == 1


def test_update_recomputes_next_run_and_disable_keeps_history(monkeypatch) -> None:
    user = _user()
    subscription_id = _create_sub(user, enabled=True)
    with SessionLocal() as db:
        before = db.get(Subscription, subscription_id)
        old_next = before.next_run_at

    preview = invoke_skill(
        "subscription_manage",
        {
            "action": "update",
            "subscription_id": subscription_id,
            "schedule_expr": "30m",
            "query": "光伏 行业 最新动态",
            "confirm": False,
        },
        _context(user),
    )["result"]
    assert preview["status"] == "NEED_CONFIRMATION"
    with SessionLocal() as db:
        row = db.get(Subscription, subscription_id)
        assert row.schedule_expr == "1h"
        assert row.query_config["query"] == "新能源汽车政策最新变化"

    monkeypatch.setattr(
        "app.services.subscriptions.run_workflow",
        lambda *args, **kwargs: _workflow_result(with_evidence=False),
    )
    assert execute_subscription(subscription_id, user_id=user.id)["status"] == "NO_CHANGE"

    updated = invoke_skill(
        "subscription_manage",
        {
            "action": "update",
            "subscription_id": subscription_id,
            "schedule_expr": "30m",
            "query": "光伏 行业 最新动态",
            "confirm": True,
        },
        _context(user),
    )["result"]
    assert updated["status"] == "OK", updated["message"]
    assert updated["subscription"]["schedule_expr"] == "30m"
    assert updated["subscription"]["query"] == "光伏 行业 最新动态"
    with SessionLocal() as db:
        row = db.get(Subscription, subscription_id)
        assert row.next_run_at != old_next

    disable_preview = invoke_skill(
        "subscription_manage",
        {"action": "disable", "subscription_id": subscription_id, "confirm": False},
        _context(user),
    )["result"]
    assert disable_preview["status"] == "NEED_CONFIRMATION"
    with SessionLocal() as db:
        assert db.get(Subscription, subscription_id).enabled is True

    disabled = invoke_skill(
        "subscription_manage",
        {"action": "disable", "subscription_id": subscription_id, "confirm": True},
        _context(user),
    )["result"]
    assert disabled["status"] == "OK"
    assert disabled["subscription"]["enabled"] is False
    assert disabled["subscription"]["next_run_at"] is None
    with SessionLocal() as db:
        runs = (
            db.query(SubscriptionRun)
            .filter(SubscriptionRun.subscription_id == subscription_id)
            .all()
        )
        assert len(runs) == 1


def test_write_actions_require_confirmation_without_db_changes() -> None:
    user = _user()
    source_id = _create_sub(user)
    with SessionLocal() as db:
        count_before = db.query(Subscription).filter(Subscription.user_id == user.id).count()

    create_preview = invoke_skill(
        "subscription_manage",
        {
            "action": "create",
            "name": "未确认订阅",
            "query": "消费 行业 动态",
            "schedule_type": "interval",
            "schedule_expr": "1h",
            "copy_delivery_from_subscription_id": source_id,
            "confirm": False,
        },
        _context(user),
    )["result"]
    assert create_preview["status"] == "NEED_CONFIRMATION"
    assert create_preview["preview"]["delivery_target"].endswith("****9876")

    toggle_preview = invoke_skill(
        "subscription_manage",
        {
            "action": "set_enabled",
            "subscription_id": source_id,
            "enabled": True,
            "confirm": False,
        },
        _context(user),
    )["result"]
    assert toggle_preview["status"] == "NEED_CONFIRMATION"

    with SessionLocal() as db:
        rows = db.query(Subscription).filter(Subscription.user_id == user.id).all()
        assert len(rows) == count_before
        assert db.get(Subscription, source_id).enabled is False


def test_delete_requires_confirmation_and_removes_records(monkeypatch) -> None:
    owner = _user()
    other = _user()
    subscription_id, delivery_id, _ = _failing_delivery(monkeypatch, owner)
    with SessionLocal() as db:
        run_id = db.scalar(
            select(SubscriptionRun.id).where(
                SubscriptionRun.subscription_id == subscription_id
            )
        )

    denied = invoke_skill(
        "subscription_manage",
        {"action": "delete", "subscription_id": subscription_id, "confirm": False},
        _context(other),
    )["result"]
    assert denied["status"] == "NOT_FOUND"

    preview = invoke_skill(
        "subscription_manage",
        {"action": "delete", "subscription_id": subscription_id, "confirm": False},
        _context(owner),
    )["result"]
    assert preview["status"] == "NEED_CONFIRMATION"
    assert preview["preview"]["action"] == "delete"
    assert preview["preview"]["subscription_id"] == subscription_id
    with SessionLocal() as db:
        assert db.get(Subscription, subscription_id) is not None

    deleted = invoke_skill(
        "subscription_manage",
        {"action": "delete", "subscription_id": subscription_id, "confirm": True},
        _context(owner),
    )["result"]
    assert deleted["status"] == "OK", deleted["message"]
    assert deleted["subscription"] is None
    with SessionLocal() as db:
        assert db.get(Subscription, subscription_id) is None
        assert db.get(SubscriptionRun, run_id) is None
        assert db.get(Delivery, delivery_id) is None
    listed = invoke_skill("subscription_manage", {"action": "list"}, _context(owner))["result"]
    assert listed["subscriptions"] == []


def test_send_test_success_idempotent_and_rate_limited(monkeypatch) -> None:
    user = _user()
    subscription_id = _create_sub(user, name="测试订阅")
    sent: list[str] = []

    def fake_send(webhook, report, secret=""):
        assert webhook == WEBHOOK
        assert secret == SECRET
        sent.append(report)
        return "ok"

    monkeypatch.setattr("app.services.subscriptions.send_feishu", fake_send)
    args = {
        "action": "send_test",
        "subscription_id": subscription_id,
        "request_key": "test-feishu-0001",
    }
    preview = invoke_skill(
        "notification_push", {**args, "confirm": False}, _context(user)
    )["result"]
    assert preview["status"] == "NEED_CONFIRMATION"
    assert preview["preview"]["delivery_target"].endswith("****9876")
    assert sent == []

    first = invoke_skill(
        "notification_push", {**args, "confirm": True}, _context(user)
    )["result"]
    assert first["status"] == "OK", first["message"]
    delivery = first["delivery"]
    assert delivery["status"] == "SUCCEEDED"
    assert delivery["attempt_count"] == 1
    assert len(sent) == 1
    assert "【订阅测试】测试订阅" in sent[0]
    assert "连通性测试消息" in sent[0]

    repeated = invoke_skill(
        "notification_push", {**args, "confirm": True}, _context(user)
    )["result"]
    assert repeated["status"] == "OK"
    assert repeated["delivery"]["delivery_id"] == delivery["delivery_id"]
    assert "未重复发送" in repeated["message"]
    assert len(sent) == 1

    limited = invoke_skill(
        "notification_push",
        {
            "action": "send_test",
            "subscription_id": subscription_id,
            "request_key": "test-feishu-0002",
            "confirm": True,
        },
        _context(user),
    )["result"]
    assert limited["status"] == "RATE_LIMITED"
    assert len(sent) == 1

    # 测试投递使用 trigger_type=TEST 的合成运行，不进入订阅运行列表/游标。
    with SessionLocal() as db:
        test_runs = (
            db.query(SubscriptionRun)
            .filter(
                SubscriptionRun.subscription_id == subscription_id,
                SubscriptionRun.trigger_type == "TEST",
            )
            .all()
        )
        assert len(test_runs) == 1
        # 真实执行不读取 TEST 运行、也不被其阻塞。
    monkeypatch.setattr(
        "app.services.subscriptions.run_workflow",
        lambda *args, **kwargs: _workflow_result(with_evidence=False),
    )
    executed = execute_subscription(subscription_id, user_id=user.id)
    assert executed["status"] == "NO_CHANGE"


def test_retry_delivery_only_for_failed_and_succeeded_not_resent(monkeypatch) -> None:
    user = _user()
    subscription_id, delivery_id, workflow_calls = _failing_delivery(monkeypatch, user)
    sent: list[str] = []

    def ok_send(webhook, report, secret=""):
        sent.append(report)
        return "ok"

    monkeypatch.setattr("app.services.subscriptions.send_feishu", ok_send)
    preview = invoke_skill(
        "notification_push",
        {"action": "retry_delivery", "delivery_id": delivery_id, "confirm": False},
        _context(user),
    )["result"]
    assert preview["status"] == "NEED_CONFIRMATION"
    assert sent == []

    retried = invoke_skill(
        "notification_push",
        {"action": "retry_delivery", "delivery_id": delivery_id, "confirm": True},
        _context(user),
    )["result"]
    assert retried["status"] == "OK", retried["message"]
    assert retried["delivery"]["status"] == "SUCCEEDED"
    assert retried["delivery"]["attempt_count"] == 2
    assert len(sent) == 1
    assert len(workflow_calls) == 1

    again = invoke_skill(
        "notification_push",
        {"action": "retry_delivery", "delivery_id": delivery_id, "confirm": True},
        _context(user),
    )["result"]
    assert again["status"] == "ALREADY_DELIVERED"
    assert len(sent) == 1
    assert len(workflow_calls) == 1


def test_retry_delivery_concurrent_only_sends_once(monkeypatch) -> None:
    user = _user()
    _, delivery_id, _ = _failing_delivery(monkeypatch, user)
    entered = threading.Event()
    release = threading.Event()
    sent: list[str] = []

    def slow_send(webhook, report, secret=""):
        sent.append(report)
        entered.set()
        assert release.wait(timeout=10)
        return "ok"

    monkeypatch.setattr("app.services.subscriptions.send_feishu", slow_send)
    first_results: list[dict] = []
    worker = threading.Thread(
        target=lambda: first_results.append(
            invoke_skill(
                "notification_push",
                {
                    "action": "retry_delivery",
                    "delivery_id": delivery_id,
                    "confirm": True,
                },
                _context(user),
            )["result"]
        )
    )
    worker.start()
    assert entered.wait(timeout=10)
    second = invoke_skill(
        "notification_push",
        {"action": "retry_delivery", "delivery_id": delivery_id, "confirm": True},
        _context(user),
    )["result"]
    assert second["status"] == "IN_PROGRESS"
    release.set()
    worker.join(timeout=15)
    assert not worker.is_alive()
    assert first_results[0]["status"] == "OK"
    assert len(sent) == 1
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        assert delivery.status == "SUCCEEDED"
        assert delivery.attempt_count == 2


def test_mcp_skill_list_hides_self_skills_and_invoke_denied() -> None:
    listing = mcp_skill_list()
    ids = {item["skill_id"] for item in listing["results"]}
    assert {"news_search", "subscription_search"}.issubset(ids)
    assert "subscription_manage" not in ids
    assert "notification_push" not in ids
    assert "cs_faq" not in ids

    manage = mcp_skill_invoke("subscription_manage", {"action": "list"})
    assert manage["status"] == "ERROR"
    assert manage["code"] == 40302
    push = mcp_skill_invoke(
        "notification_push", {"action": "get_delivery", "delivery_id": 1}
    )
    assert push["status"] == "ERROR"
    assert push["code"] == 40302


def _auth_headers(client: TestClient) -> dict[str, str]:
    username = f"rest_p1_{uuid.uuid4().hex[:10]}"
    password = "test-password-123"
    client.post(
        "/api/v1/auth/register", json={"username": username, "password": password}
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    return {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


def test_subscription_skill_rest_invoke_and_context_guard() -> None:
    with TestClient(app) as client:
        headers = _auth_headers(client)
        response = client.post(
            "/api/v1/skills/subscription_manage/invoke",
            headers=headers,
            json={"arguments": {"action": "list"}},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["status"] == "OK"
        assert data["result"]["status"] == "OK"

    with pytest.raises(AppError) as caught:
        invoke_skill(
            "subscription_manage",
            {"action": "list"},
            SkillContext(user_id=None, role="SERVICE"),
        )
    assert caught.value.status_code == 403
    assert caught.value.code == 40302

    with pytest.raises(AppError) as denied:
        invoke_skill(
            "subscription_manage",
            {"action": "list"},
            SkillContext(user_id=1, role="GUEST"),
        )
    assert denied.value.status_code == 403
    assert denied.value.code == 40303