from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.db import SessionLocal, init_db
from app.db.models import Delivery, Subscription, SubscriptionRun, User
from app.main import app
from app.rag.orchestrator import SearchOutcome
from app.rag.retriever import RetrievedChunk
from app.scheduler import poll_due_subscriptions
from app.services.llm_gateway import LLMCompletion, LLMGateway
from app.services.notifications import (
    NotificationError,
    build_feishu_payload,
    send_feishu,
    validate_feishu_webhook,
)
from app.services.subscriptions import (
    claim_delivery,
    compute_next_run,
    create_subscription,
    deliver_delivery,
    due_subscription_ids,
    execute_subscription,
    recover_interrupted_runs,
)
from app.skills.registry import register_configured_skills
from app.workflows.engine import run_workflow
from app.workflows.registry import register_configured_workflows

WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/test-token-1234"


@pytest.fixture(autouse=True)
def configured_runtime():
    init_db()
    register_configured_skills()
    register_configured_workflows()


@pytest.fixture
def user() -> User:
    with SessionLocal() as db:
        row = User(
            username=f"subscription_{uuid.uuid4().hex[:12]}",
            password_hash="",
            role="USER",
            status="ACTIVE",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row


def _subscription(user: User, *, enabled: bool = False) -> int:
    return create_subscription(
        user=user,
        name="电商规则监测",
        query="淘宝商家规则最新变化",
        schedule_type="interval",
        schedule_expr="1h",
        timezone_name="Asia/Shanghai",
        delivery_channel="feishu",
        delivery_config={"webhook": WEBHOOK, "secret": "signing-secret"},
        enabled=enabled,
    )


def _workflow_result(*, with_evidence: bool = True) -> dict:
    return {
        "run_id": 10001,
        "status": "SUCCEEDED",
        "state": {
            "answer": "本次有一条新增规则。[1]" if with_evidence else "本次没有新增。",
            "citations": [
                {
                    "index": 1,
                    "title": "淘宝规则更新",
                    "source": "离线测试",
                    "source_url": "https://example.com/rule",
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


def test_successful_delivery_then_skips_seen_documents(monkeypatch, user) -> None:
    subscription_id = _subscription(user)
    calls = []
    results = [_workflow_result(), _workflow_result(with_evidence=False)]
    sent = []

    def fake_workflow(*args, **kwargs):
        calls.append(kwargs)
        return results[len(calls) - 1]

    monkeypatch.setattr("app.services.subscriptions.run_workflow", fake_workflow)
    monkeypatch.setattr(
        "app.services.subscriptions.send_feishu",
        lambda webhook, report, secret="": sent.append((webhook, report, secret)) or "ok",
    )

    first = execute_subscription(subscription_id, user_id=user.id)
    second = execute_subscription(subscription_id, user_id=user.id)

    assert first["status"] == "SUCCEEDED"
    assert first["delivery"]["status"] == "SUCCEEDED"
    assert first["delivery"]["attempt_count"] == 1
    assert "本次有一条新增规则" in first["report"]
    assert "https://example.com/rule" in first["report"]
    assert "发布时间：2026-12-18" in first["report"]
    assert second["status"] == "NO_CHANGE"
    assert second["delivery"] is None
    assert calls[0]["input_data"]["seen_document_ids"] == []
    assert calls[0]["input_data"]["lookback_days"] == 7
    assert calls[1]["input_data"]["seen_document_ids"] == [10, 11]
    assert len(sent) == 1
    assert sent[0][2] == "signing-secret"


def test_delivery_failure_retries_without_reanalysis(monkeypatch, user) -> None:
    subscription_id = _subscription(user)
    workflow_calls = []
    attempts = []

    def fake_workflow(*args, **kwargs):
        workflow_calls.append(1)
        return _workflow_result()

    def flaky_send(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise NotificationError("模拟飞书失败")
        return "ok"

    monkeypatch.setattr("app.services.subscriptions.run_workflow", fake_workflow)
    monkeypatch.setattr("app.services.subscriptions.send_feishu", flaky_send)

    failed = execute_subscription(subscription_id, user_id=user.id)
    assert failed["status"] == "DELIVERY_FAILED"
    assert failed["delivery"]["status"] == "FAILED"
    with pytest.raises(AppError) as conflict:
        execute_subscription(subscription_id, user_id=user.id)
    assert conflict.value.status_code == 409

    retried = deliver_delivery(failed["delivery"]["delivery_id"], user_id=user.id)
    assert retried["status"] == "SUCCEEDED"
    assert retried["delivery"]["attempt_count"] == 2
    assert len(workflow_calls) == 1
    assert len(attempts) == 2
    with SessionLocal() as db:
        subscription = db.get(Subscription, subscription_id)
        run = db.get(SubscriptionRun, failed["subscription_run_id"])
        assert subscription.last_success_at is not None
        assert run.cursor_json["seen_document_ids"] == [10, 11]


def test_schedule_calculation_and_due_query(user) -> None:
    now = datetime(2026, 12, 19, 0, 0, tzinfo=timezone.utc)
    assert compute_next_run("interval", "30m", "Asia/Shanghai", now=now) == now + timedelta(
        minutes=30
    )
    assert compute_next_run("cron", "0 9 * * *", "Asia/Shanghai", now=now) == now + timedelta(
        hours=1
    )
    with pytest.raises(ValueError):
        compute_next_run("interval", "1s", "Asia/Shanghai", now=now)
    with pytest.raises(ValueError):
        compute_next_run("cron", "invalid", "Asia/Shanghai", now=now)

    subscription_id = _subscription(user, enabled=True)
    with SessionLocal() as db:
        row = db.get(Subscription, subscription_id)
        row.next_run_at = now - timedelta(minutes=1)
        db.commit()
    assert subscription_id in due_subscription_ids(now)


@pytest.mark.asyncio
async def test_scheduler_poll_executes_due_subscription(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("app.scheduler.due_subscription_ids", lambda: [42])

    def fake_execute(subscription_id, **kwargs):
        calls.append((subscription_id, kwargs))
        return {"status": "NO_CHANGE"}

    monkeypatch.setattr("app.scheduler.execute_subscription", fake_execute)
    await poll_due_subscriptions()
    assert calls == [(42, {"trigger_type": "SCHEDULED"})]


def test_subscription_digest_filters_seen_and_uses_digest_prompt(monkeypatch, user) -> None:
    now = datetime.now(timezone.utc)
    chunks = [
        RetrievedChunk(
            chunk_id=1,
            document_id=1,
            title="旧资料",
            source="离线测试",
            source_url="https://example.com/old",
            publish_time=(now - timedelta(days=1)).isoformat(),
            content="旧内容。",
            score=0.9,
        ),
        RetrievedChunk(
            chunk_id=2,
            document_id=2,
            title="新增规则",
            source="离线测试",
            source_url="https://example.com/new",
            publish_time=(now - timedelta(days=1)).isoformat(),
            content="新规则将于下月生效。",
            score=0.8,
        ),
        RetrievedChunk(
            chunk_id=3,
            document_id=3,
            title="过期资料",
            source="离线测试",
            source_url="https://example.com/expired",
            publish_time=(now - timedelta(days=30)).isoformat(),
            content="这是很久以前的资料。",
            score=0.85,
        ),
        RetrievedChunk(
            chunk_id=4,
            document_id=4,
            title="日期未知",
            source="离线测试",
            source_url="https://example.com/unknown",
            publish_time=None,
            content="发布日期无法确认的资料。",
            score=0.8,
        ),
    ]
    monkeypatch.setattr(
        "app.skills.packages.subscription_search.scripts.adapter.search_and_ingest",
        lambda *args, **kwargs: SearchOutcome(
            chunks=chunks,
            mode="web",
            search_results=4,
            ingested_documents=2,
        ),
    )
    captured = {}

    def fake_llm(self, messages):
        captured["messages"] = messages
        return LLMCompletion(content="新规则将于下月生效。[1]")

    monkeypatch.setattr(LLMGateway, "complete_chat", fake_llm)
    result = run_workflow(
        "subscription_digest",
        message="淘宝商家规则最新变化",
        user_id=user.id,
        input_data={"seen_document_ids": [1]},
    )

    assert result["status"] == "SUCCEEDED"
    retrieve = result["state"]["nodes"]["retrieve"]["result"]
    assert retrieve["count"] == 1
    assert retrieve["document_ids"] == [2]
    assert retrieve["results"][0]["title"] == "新增规则"
    assert result["state"]["answer"] == "新规则将于下月生效。[1]"
    assert "商业订阅摘要助手" in captured["messages"][0]["content"]
    assert "只根据本次新增资料" in captured["messages"][-1]["content"]


def test_recovery_marks_interrupted_analysis_and_delivery(user) -> None:
    subscription_id = _subscription(user)
    with SessionLocal() as db:
        delivery_run = SubscriptionRun(
            subscription_id=subscription_id,
            scheduled_at=datetime.now(timezone.utc),
            trigger_type="SCHEDULED",
            status="RUNNING",
            active_key=str(subscription_id),
            cursor_json={"seen_document_ids": [], "document_ids": [10]},
        )
        analysis_run = SubscriptionRun(
            subscription_id=subscription_id,
            scheduled_at=datetime.now(timezone.utc) + timedelta(microseconds=1),
            trigger_type="MANUAL",
            status="RUNNING",
            active_key=None,  # 迁移前遗留的 RUNNING 行（无 active_key）
            cursor_json={"seen_document_ids": [], "document_ids": []},
        )
        db.add_all([delivery_run, analysis_run])
        db.flush()
        delivery = Delivery(
            subscription_id=subscription_id,
            subscription_run_id=delivery_run.id,
            channel="feishu",
            target_masked="masked",
            payload_json={"text": "已生成报告"},
            status="SENDING",
            idempotency_key=f"test-recovery-{uuid.uuid4().hex}",
        )
        db.add(delivery)
        db.commit()
        delivery_id = delivery.id
        analysis_id = analysis_run.id

    recover_interrupted_runs()
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        delivery_run = db.get(SubscriptionRun, delivery.subscription_run_id)
        analysis_run = db.get(SubscriptionRun, analysis_id)
        assert delivery.status == "FAILED"
        assert delivery_run.status == "DELIVERY_FAILED"
        assert delivery_run.active_key is None
        assert analysis_run.status == "FAILED"
        assert analysis_run.active_key is None
        assert "进程重启" in analysis_run.error


def test_concurrent_manual_runs_only_one_creates_workflow(monkeypatch, user) -> None:
    subscription_id = _subscription(user)
    entered = threading.Event()
    release = threading.Event()
    workflow_calls: list[int] = []

    def slow_workflow(*args, **kwargs):
        workflow_calls.append(1)
        entered.set()
        assert release.wait(timeout=10)
        return _workflow_result(with_evidence=False)

    monkeypatch.setattr("app.services.subscriptions.run_workflow", slow_workflow)
    results: list[dict] = []

    def first_run() -> None:
        results.append(execute_subscription(subscription_id, user_id=user.id))

    worker = threading.Thread(target=first_run)
    worker.start()
    assert entered.wait(timeout=10)

    with pytest.raises(AppError) as conflict:
        execute_subscription(subscription_id, user_id=user.id)
    assert conflict.value.status_code == 409
    assert conflict.value.code == 40902

    release.set()
    worker.join(timeout=15)
    assert not worker.is_alive()
    assert results[0]["status"] == "NO_CHANGE"
    assert len(workflow_calls) == 1
    with SessionLocal() as db:
        runs = db.scalars(
            select(SubscriptionRun).where(
                SubscriptionRun.subscription_id == subscription_id
            )
        ).all()
        assert len(runs) == 1
        assert runs[0].active_key is None


def test_active_key_unique_constraint_and_cleared_allows_next_run(
    monkeypatch, user
) -> None:
    subscription_id = _subscription(user)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add(
            SubscriptionRun(
                subscription_id=subscription_id,
                scheduled_at=now,
                trigger_type="MANUAL",
                status="RUNNING",
                active_key=str(subscription_id),
                cursor_json={},
            )
        )
        db.commit()
        db.add(
            SubscriptionRun(
                subscription_id=subscription_id,
                scheduled_at=now + timedelta(microseconds=1),
                trigger_type="MANUAL",
                status="RUNNING",
                active_key=str(subscription_id),
                cursor_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        # 清理直接插入的运行占坑行，改由真实执行路径验证终态清空后可再次运行。
        rows = db.scalars(
            select(SubscriptionRun).where(
                SubscriptionRun.subscription_id == subscription_id
            )
        ).all()
        for row in rows:
            db.delete(row)
        db.commit()

    calls: list[int] = []

    def fake_workflow(*args, **kwargs):
        calls.append(1)
        return _workflow_result(with_evidence=False)

    monkeypatch.setattr("app.services.subscriptions.run_workflow", fake_workflow)
    first = execute_subscription(subscription_id, user_id=user.id)
    assert first["status"] == "NO_CHANGE"
    with SessionLocal() as db:
        run = db.get(SubscriptionRun, first["subscription_run_id"])
        assert run.active_key is None
    second = execute_subscription(subscription_id, user_id=user.id)
    assert second["status"] == "NO_CHANGE"
    assert len(calls) == 2

    def failing_workflow(*args, **kwargs):
        raise RuntimeError("模拟工作流异常")

    monkeypatch.setattr("app.services.subscriptions.run_workflow", failing_workflow)
    failed = execute_subscription(subscription_id, user_id=user.id)
    assert failed["status"] == "FAILED"
    with SessionLocal() as db:
        run = db.get(SubscriptionRun, failed["subscription_run_id"])
        assert run.active_key is None


def test_concurrent_delivery_retry_sends_once(monkeypatch, user) -> None:
    subscription_id = _subscription(user)
    monkeypatch.setattr(
        "app.services.subscriptions.run_workflow", lambda *args, **kwargs: _workflow_result()
    )
    monkeypatch.setattr(
        "app.services.subscriptions.send_feishu",
        lambda *args, **kwargs: (_ for _ in ()).throw(NotificationError("模拟飞书失败")),
    )
    failed = execute_subscription(subscription_id, user_id=user.id)
    delivery_id = failed["delivery"]["delivery_id"]
    assert failed["status"] == "DELIVERY_FAILED"

    entered = threading.Event()
    release = threading.Event()
    sends: list[str] = []

    def slow_send(webhook, report, secret=""):
        sends.append(report)
        entered.set()
        assert release.wait(timeout=10)
        return "ok"

    monkeypatch.setattr("app.services.subscriptions.send_feishu", slow_send)
    results: list[dict] = []
    worker = threading.Thread(
        target=lambda: results.append(deliver_delivery(delivery_id, user_id=user.id))
    )
    worker.start()
    assert entered.wait(timeout=10)

    with pytest.raises(AppError) as conflict:
        deliver_delivery(delivery_id, user_id=user.id)
    assert conflict.value.status_code == 409
    assert conflict.value.code == 40903

    release.set()
    worker.join(timeout=15)
    assert not worker.is_alive()
    assert results[0]["status"] == "SUCCEEDED"
    assert len(sends) == 1
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        assert delivery.status == "SUCCEEDED"
        assert delivery.attempt_count == 2  # 首次失败 1 次 + 并发重试仅 1 次


def test_claim_delivery_return_semantics(user) -> None:
    subscription_id = _subscription(user)
    with SessionLocal() as db:
        run = SubscriptionRun(
            subscription_id=subscription_id,
            scheduled_at=datetime.now(timezone.utc),
            trigger_type="MANUAL",
            status="RUNNING",
            active_key=str(subscription_id),
            cursor_json={},
        )
        db.add(run)
        db.flush()
        delivery = Delivery(
            subscription_id=subscription_id,
            subscription_run_id=run.id,
            channel="feishu",
            target_masked="masked",
            payload_json={"text": "测试报告"},
            status="PENDING",
            idempotency_key=f"claim-{uuid.uuid4().hex}",
            attempt_count=0,
        )
        db.add(delivery)
        db.commit()
        delivery_id = delivery.id

    assert claim_delivery(delivery_id) == "CLAIMED"
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        assert delivery.status == "SENDING"
        assert delivery.attempt_count == 1
    assert claim_delivery(delivery_id) == "SENDING"
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        assert delivery.attempt_count == 1  # 未取得发送权时不增加次数
        delivery.status = "SUCCEEDED"
        db.commit()
    assert claim_delivery(delivery_id) == "SUCCEEDED"
    assert claim_delivery(987654321) == "NOT_FOUND"


def test_feishu_payload_validation_and_response(monkeypatch) -> None:
    with pytest.raises(ValueError):
        validate_feishu_webhook("http://open.feishu.cn/open-apis/bot/v2/hook/abc")
    with pytest.raises(ValueError):
        validate_feishu_webhook("https://example.com/open-apis/bot/v2/hook/abc")
    payload = build_feishu_payload("测试摘要", "secret")
    assert payload["content"]["text"] == "测试摘要"
    assert payload["timestamp"]
    assert payload["sign"]

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"code": 0, "msg": "success"}

    monkeypatch.setattr("app.services.notifications.httpx.post", lambda *args, **kwargs: Response())
    assert send_feishu(WEBHOOK, "测试摘要") == "success"


def _auth(client: TestClient, prefix: str) -> dict[str, str]:
    username = f"{prefix}_{uuid.uuid4().hex[:10]}"
    password = "test-password-123"
    client.post("/api/v1/auth/register", json={"username": username, "password": password})
    login = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    return {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


def test_subscription_api_secrets_manual_run_and_owner_isolation(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.subscriptions.run_workflow", lambda *args, **kwargs: _workflow_result()
    )
    monkeypatch.setattr("app.services.subscriptions.send_feishu", lambda *args, **kwargs: "ok")
    with TestClient(app) as client:
        headers = _auth(client, "subscription_api")
        other_headers = _auth(client, "subscription_other")
        payload = {
            "name": "平台规则订阅",
            "query": "京东商家规则最新变化",
            "schedule_type": "interval",
            "schedule_expr": "1h",
            "timezone": "Asia/Shanghai",
            "delivery_channel": "feishu",
            "delivery": {"webhook": WEBHOOK, "secret": "very-secret"},
            "enabled": True,
            "lookback_days": 3,
        }
        created = client.post("/api/v1/subscriptions", headers=headers, json=payload)
        assert created.status_code == 201, created.text
        body = created.json()["data"]
        subscription_id = body["subscription_id"]
        assert WEBHOOK not in created.text
        assert "very-secret" not in created.text
        assert "****1234" in body["delivery_target"]
        assert body["lookback_days"] == 3
        with SessionLocal() as db:
            row = db.get(Subscription, subscription_id)
            assert WEBHOOK not in row.delivery_config_ciphertext
            assert "very-secret" not in row.delivery_config_ciphertext

        patched_query = client.patch(
            f"/api/v1/subscriptions/{subscription_id}",
            headers=headers,
            json={"query": "京东规则更新"},
        )
        assert patched_query.status_code == 200, patched_query.text
        assert patched_query.json()["data"]["lookback_days"] == 3
        patched_lookback = client.patch(
            f"/api/v1/subscriptions/{subscription_id}",
            headers=headers,
            json={"lookback_days": 14},
        )
        assert patched_lookback.status_code == 200, patched_lookback.text
        assert patched_lookback.json()["data"]["lookback_days"] == 14
        assert patched_lookback.json()["data"]["query"] == "京东规则更新"

        invalid = client.post(
            "/api/v1/subscriptions",
            headers=headers,
            json={**payload, "delivery": {"webhook": "https://example.com/hook"}},
        )
        assert invalid.status_code == 400
        assert client.get(
            f"/api/v1/subscriptions/{subscription_id}", headers=other_headers
        ).status_code == 404

        executed = client.post(
            f"/api/v1/subscriptions/{subscription_id}/run", headers=headers
        )
        assert executed.status_code == 200, executed.text
        run_id = executed.json()["data"]["subscription_run_id"]
        assert executed.json()["data"]["status"] == "SUCCEEDED"
        history = client.get("/api/v1/subscription-runs", headers=headers)
        assert history.json()["data"]["total"] == 1
        deliveries = client.get("/api/v1/deliveries", headers=headers)
        assert deliveries.json()["data"]["items"][0]["status"] == "SUCCEEDED"
        assert client.get(
            f"/api/v1/subscription-runs/{run_id}", headers=other_headers
        ).status_code == 404

        disabled = client.post(
            f"/api/v1/subscriptions/{subscription_id}/disable", headers=headers
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["data"]["enabled"] is False
        assert disabled.json()["data"]["next_run_at"] is None

        deleted = client.delete(f"/api/v1/subscriptions/{subscription_id}", headers=headers)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["data"]["deleted"] is True
        assert deleted.json()["data"]["subscription_id"] == subscription_id
        assert client.get(
            f"/api/v1/subscriptions/{subscription_id}", headers=headers
        ).status_code == 404
        assert client.get("/api/v1/subscription-runs", headers=headers).json()["data"]["total"] == 0
        assert client.get("/api/v1/deliveries", headers=headers).json()["data"]["total"] == 0
        with SessionLocal() as db:
            assert db.get(Subscription, subscription_id) is None
            assert db.query(SubscriptionRun).filter_by(subscription_id=subscription_id).count() == 0
            assert db.query(Delivery).filter_by(subscription_id=subscription_id).count() == 0


def test_execute_subscription_does_not_deliver_non_substantive_digest(
    monkeypatch, user
) -> None:
    subscription_id = _subscription(user)
    result = _workflow_result()
    result["state"]["answer"] = (
        "根据当前提供的检索资料，无法提取出关于该主题的具体新增动态。[1]"
    )
    result["state"]["nodes"]["retrieve"]["result"]["diagnostics"] = {
        "candidate_documents": 3,
        "selected_documents": 1,
    }
    sent: list[str] = []
    monkeypatch.setattr(
        "app.services.subscriptions.run_workflow", lambda *args, **kwargs: result
    )
    monkeypatch.setattr(
        "app.services.subscriptions.send_feishu",
        lambda webhook, report, secret="": sent.append(report) or "ok",
    )

    run = execute_subscription(subscription_id, user_id=user.id)

    assert run["status"] == "NO_CHANGE"
    assert run["delivery"] is None
    assert sent == []
    assert run["diagnostics"]["candidate_documents"] == 3
    assert run["diagnostics"]["reason"] == "NO_SUBSTANTIVE_DIGEST"
    with SessionLocal() as db:
        rows = db.scalars(
            select(Delivery).where(Delivery.subscription_id == subscription_id)
        ).all()
        assert rows == []
