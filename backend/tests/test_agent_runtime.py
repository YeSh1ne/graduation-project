from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.agent.intent import detect_intent
from app.agent.runtime import get_agent_run, run_agent
from app.core.errors import AppError
from app.db import SessionLocal, init_db
from app.db.models import AgentRun, Conversation, Message, Subscription, ToolCall, User
from app.main import app
from app.services.llm_gateway import LLMCompletion, LLMGateway
from app.services.subscriptions import create_subscription
from app.skills.registry import register_configured_skills
from app.workflows.memory import persist_conversation_turn
from app.workflows.registry import register_configured_workflows

WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/agent-test-token-1234"


@pytest.fixture(autouse=True)
def configured_runtime():
    init_db()
    register_configured_skills()
    register_configured_workflows()


def _user(prefix: str = "agent") -> User:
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


def _conversation(user_id: int, *, status: str = "ACTIVE") -> int:
    with SessionLocal() as db:
        row = Conversation(
            user_id=user_id,
            title="Agent 测试会话",
            scene="BUSINESS_INFO",
            status=status,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id


def _subscription(user: User) -> int:
    return create_subscription(
        user=user,
        name="来源订阅",
        query="人工智能 最新消息",
        schedule_type="interval",
        schedule_expr="1d",
        timezone_name="Asia/Shanghai",
        delivery_channel="feishu",
        delivery_config={"webhook": WEBHOOK, "secret": "agent-secret"},
        enabled=False,
    )


def _mock_llm(monkeypatch, responses: list[str]):
    calls: list[list[dict[str, str]]] = []
    queue = list(responses)

    def fake(self, messages):
        calls.append(messages)
        if not queue:
            raise AssertionError("LLM 调用次数超过测试预期")
        content = queue.pop(0)
        return LLMCompletion(
            content=content if isinstance(content, str) else json.dumps(content, ensure_ascii=False),
            prompt_tokens=10,
            completion_tokens=5,
        )

    monkeypatch.setattr(LLMGateway, "complete_chat", fake)
    return calls


def _create_arguments(source_id: int) -> dict:
    return {
        "action": "create",
        "name": "AI 日报",
        "query": "人工智能 最新消息",
        "schedule_type": "interval",
        "schedule_expr": "1d",
        "timezone": "Asia/Shanghai",
        "copy_delivery_from_subscription_id": source_id,
        "request_key": "agent-create-0001",
        "confirm": True,
    }


def _preview_run(monkeypatch, user: User, source_id: int) -> tuple[dict, list]:
    calls = _mock_llm(
        monkeypatch,
        [
            json.dumps({"action": "tool", "tool": "subscription_manage", "arguments": {"action": "list"}}),
            json.dumps(
                {
                    "action": "tool",
                    "tool": "subscription_manage",
                    "arguments": _create_arguments(source_id),
                },
                ensure_ascii=False,
            ),
        ],
    )
    result = run_agent("帮我列一下订阅，并每天定时推送人工智能资讯", user, trace_id="agent-trace-1")
    return result, calls


def test_intent_rules_and_unsupported_no_tool_or_llm(monkeypatch) -> None:
    assert detect_intent("帮我每天推送人工智能新闻") == "SUBSCRIPTION"
    assert detect_intent("帮我对比小米和华为的竞品渠道") == "UNSUPPORTED"
    assert detect_intent("最近人工智能行业融资事件") == "NEWS"

    def forbidden(self, messages):
        raise AssertionError("UNSUPPORTED 不应调用模型")

    monkeypatch.setattr(LLMGateway, "complete_chat", forbidden)
    user = _user()
    result = run_agent("竞品对比一下小米和华为", user)
    assert result["status"] == "SUCCEEDED"
    assert result["intent"] == "UNSUPPORTED"
    assert "暂未开放" in result["state"]["answer"]
    assert result["state"]["steps"] == []


def test_news_delegates_business_workflow_without_duplicate_messages(monkeypatch) -> None:
    user = _user()

    def fake_workflow(workflow_id, **kwargs):
        assert workflow_id == "business_news"
        assert kwargs["conversation_id"] is not None
        persist_conversation_turn(
            conversation_id=kwargs["conversation_id"],
            user_id=kwargs["user_id"],
            workflow_id=workflow_id,
            run_id=777,
            message=kwargs["message"],
            answer="人工智能融资动态。[1]",
            citations=[
                {
                    "index": 1,
                    "document_id": 5,
                    "chunk_id": 9,
                    "title": "融资资讯",
                    "source": "测试来源",
                    "source_url": "https://example.com/news",
                    "publish_time": "2026-12-19T00:00:00+08:00",
                }
            ],
            usage={"prompt_tokens": 20, "completion_tokens": 8},
            search_query=kwargs["message"],
            history_count=0,
            trace_id=kwargs["trace_id"],
        )
        return {
            "run_id": 777,
            "status": "SUCCEEDED",
            "state": {
                "answer": "人工智能融资动态。[1]",
                "citations": [
                    {
                        "index": 1,
                        "document_id": 5,
                        "chunk_id": 9,
                        "title": "融资资讯",
                        "source": "测试来源",
                        "source_url": "https://example.com/news",
                        "publish_time": "2026-12-19T00:00:00+08:00",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 8},
                "errors": [],
            },
        }

    monkeypatch.setattr("app.agent.runtime.run_workflow", fake_workflow)
    result = run_agent("最近人工智能融资事件", user)
    assert result["status"] == "SUCCEEDED"
    assert result["intent"] == "NEWS"
    assert result["state"]["delegated_workflow_run_id"] == 777
    assert result["state"]["answer"] == "人工智能融资动态。[1]"
    with SessionLocal() as db:
        messages = db.scalars(
            select(Message)
            .where(Message.conversation_id == result["conversation_id"])
            .order_by(Message.id)
        ).all()
        assert [(item.role, item.content) for item in messages] == [
            ("user", "最近人工智能融资事件"),
            ("assistant", "人工智能融资动态。[1]"),
        ]


def test_multistep_list_then_create_preview_waiting_and_no_db_write(monkeypatch) -> None:
    user = _user()
    source_id = _subscription(user)
    result, calls = _preview_run(monkeypatch, user, source_id)
    assert len(calls) == 2
    # SKILL.md 正文随工具说明进入系统 Prompt，而不是只靠 manifest 的一段描述。
    assert "确认与安全约束" in calls[0][0]["content"]
    assert "商业订阅管理" in calls[0][0]["content"]
    assert result["status"] == "WAITING_CONFIRMATION"
    assert result["intent"] == "SUBSCRIPTION"
    assert result["conversation_id"] is not None
    steps = result["state"]["steps"]
    assert [step["tool"] for step in steps] == ["subscription_manage", "subscription_manage"]
    assert [step["status"] for step in steps] == ["OK", "NEED_CONFIRMATION"]
    assert steps[1]["arguments"]["confirm"] is False
    pending = result["state"]["pending"]
    assert pending["tool"] == "subscription_manage"
    assert pending["arguments"]["action"] == "create"
    assert "confirm" not in pending["arguments"]
    assert pending["preview"]["name"] == "AI 日报"
    assert WEBHOOK not in json.dumps(result, ensure_ascii=False)
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        ) == 1
        create_call = db.scalar(
            select(ToolCall)
            .where(
                ToolCall.skill_id == "subscription_manage",
                ToolCall.user_id == user.id,
            )
            .order_by(ToolCall.id.desc())
        )
        assert create_call is not None
        assert create_call.args_json["confirm"] is False
        assert create_call.run_id == result["run_id"]
        message = db.scalar(
            select(Message)
            .where(
                Message.conversation_id == result["conversation_id"],
                Message.role == "assistant",
            )
            .order_by(Message.id.desc())
        )
        assert message is not None
        assert message.tool_calls[0]["tool"] == "agent"
        assert message.tool_calls[0]["pending"]["tool"] == "subscription_manage"


def test_confirm_replays_pending_with_confirm_true_and_creates(monkeypatch) -> None:
    user = _user()
    source_id = _subscription(user)
    preview, _ = _preview_run(monkeypatch, user, source_id)
    conversation_id = preview["conversation_id"]

    def forbidden(self, messages):
        raise AssertionError("确认重放不应再次调用模型")

    monkeypatch.setattr(LLMGateway, "complete_chat", forbidden)
    confirmed = run_agent("确认", user, conversation_id=conversation_id, trace_id="agent-confirm")
    assert confirmed["status"] == "SUCCEEDED"
    assert confirmed["intent"] == "SUBSCRIPTION"
    step = confirmed["state"]["steps"][0]
    assert step["tool"] == "subscription_manage"
    assert step["status"] == "CONFIRMED"
    assert step["result_status"] == "OK"
    assert isinstance(step["subscription_id"], int)
    with SessionLocal() as db:
        created = db.get(Subscription, step["subscription_id"])
        assert created is not None
        assert created.user_id == user.id
        assert created.name == "AI 日报"
        total = db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        )
        assert total == 2
        call = db.scalar(
            select(ToolCall)
            .where(
                ToolCall.skill_id == "subscription_manage",
                ToolCall.args_json["action"].as_string() == "create",
                ToolCall.user_id == user.id,
            )
            .order_by(ToolCall.id.desc())
        )
        assert call is not None
        assert call.args_json["confirm"] is True
    assert "已确认执行" in confirmed["state"]["answer"]


def test_cancel_does_not_execute_pending_write(monkeypatch) -> None:
    user = _user()
    source_id = _subscription(user)
    preview, _ = _preview_run(monkeypatch, user, source_id)

    def forbidden(self, messages):
        raise AssertionError("取消不应调用模型")

    monkeypatch.setattr(LLMGateway, "complete_chat", forbidden)
    cancelled = run_agent("取消", user, conversation_id=preview["conversation_id"])
    assert cancelled["status"] == "SUCCEEDED"
    assert "已取消" in cancelled["state"]["answer"]
    assert cancelled["state"]["pending"] is None
    with SessionLocal() as db:
        total = db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        )
        assert total == 1
        # 原来的待确认运行上的 pending 已被清空，避免后续“确认”误重放。
        old = db.get(AgentRun, preview["run_id"])
        assert old is not None
        assert old.state["pending"] is None


def test_duplicate_tool_arguments_are_not_executed_twice(monkeypatch) -> None:
    user = _user()
    calls = _mock_llm(
        monkeypatch,
        [
            json.dumps({"action": "tool", "tool": "subscription_manage", "arguments": {"action": "list"}}),
            json.dumps({"action": "tool", "tool": "subscription_manage", "arguments": {"action": "list"}}),
            json.dumps({"action": "final_answer", "answer": "查询完成。"}, ensure_ascii=False),
        ],
    )
    result = run_agent("帮我看看订阅", user)
    assert len(calls) == 3
    assert result["status"] == "SUCCEEDED"
    assert result["state"]["answer"] == "查询完成。"
    assert [step["status"] for step in result["state"]["steps"]] == ["OK", "DUPLICATE_CALL"]


def test_invalid_json_retries_once_then_succeeds_or_degrades(monkeypatch) -> None:
    user = _user()
    calls = _mock_llm(
        monkeypatch,
        [
            "这不是 JSON",
            json.dumps({"action": "final_answer", "answer": "重试后成功。"}, ensure_ascii=False),
        ],
    )
    recovered = run_agent("帮我查看订阅状态", user)
    assert len(calls) == 2
    assert recovered["status"] == "SUCCEEDED"
    assert recovered["state"]["answer"] == "重试后成功。"

    broken_calls = _mock_llm(monkeypatch, ["bad one", "bad two"])
    broken = run_agent("帮我查看订阅状态", _user())
    assert len(broken_calls) == 2
    assert broken["status"] == "FAILED"
    assert "格式异常" in broken["state"]["answer"]
    assert broken["state"]["errors"]


def test_max_rounds_stops_after_six_steps(monkeypatch) -> None:
    user = _user()
    calls = _mock_llm(
        monkeypatch,
        [json.dumps({"action": "tool", "tool": "subscription_manage", "arguments": {"action": "list"}})] * 6,
    )
    result = run_agent("帮我一直检查订阅", user)
    assert len(calls) == 6
    assert result["status"] == "MAX_ROUNDS"
    assert len(result["state"]["steps"]) == 6
    assert "最多 6 轮" in result["state"]["answer"]


def test_tool_timeout_is_observed_and_run_can_finish(monkeypatch) -> None:
    user = _user()
    _mock_llm(
        monkeypatch,
        [
            json.dumps({"action": "tool", "tool": "subscription_manage", "arguments": {"action": "list"}}),
            json.dumps({"action": "final_answer", "answer": "工具暂时超时，请稍后重试。"}, ensure_ascii=False),
        ],
    )
    monkeypatch.setattr(
        "app.agent.runtime.invoke_skill",
        lambda *args, **kwargs: (_ for _ in ()).throw(AppError(504, 50401, "Skill 调用超时")),
    )
    result = run_agent("帮我看看订阅", user)
    assert result["status"] == "FAILED"
    assert result["state"]["steps"][0]["status"] == "TIMEOUT"
    assert result["state"]["errors"][0]["error"] == "Skill 调用超时"
    assert "本次操作未完成" in result["state"]["answer"]


def test_null_optional_argument_is_dropped_and_preview_waits(monkeypatch) -> None:
    user = _user()
    source_id = _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "tool",
                    "tool": "subscription_manage",
                    "arguments": {
                        "action": "create",
                        "name": "小米公司动态追踪",
                        "query": "小米公司 最新新闻 产品发布 财报 股价",
                        "schedule_type": "interval",
                        "schedule_expr": "1d",
                        "timezone": "Asia/Shanghai",
                        "copy_delivery_from_subscription_id": None,
                        "request_key": "xiaomi-news-sub-001",
                        "confirm": True,
                    },
                },
                ensure_ascii=False,
            )
        ],
    )
    result = run_agent("帮我建立一个关于小米公司的消息订阅", user)
    assert result["status"] == "WAITING_CONFIRMATION"
    step = result["state"]["steps"][0]
    assert step["status"] == "NEED_CONFIRMATION"
    assert "copy_delivery_from_subscription_id" not in step["arguments"]
    pending = result["state"]["pending"]
    assert pending["tool"] == "subscription_manage"
    assert "copy_delivery_from_subscription_id" not in pending["arguments"]
    assert pending["preview"]["name"] == "小米公司动态追踪"
    assert pending["preview"]["copied_from_subscription_id"] == source_id

    confirmed = run_agent("确认", user, conversation_id=result["conversation_id"])
    assert confirmed["status"] == "SUCCEEDED"
    assert confirmed["state"]["steps"][0]["status"] == "CONFIRMED"


def test_final_answer_cannot_claim_success_after_invalid_write(monkeypatch) -> None:
    user = _user()
    _subscription(user)

    def invalid_arguments(request_key: str) -> str:
        return json.dumps(
            {
                "action": "tool",
                "tool": "subscription_manage",
                "arguments": {
                    "action": "create",
                    "name": "小米公司动态追踪",
                    "query": "小米公司 最新新闻",
                    "schedule_type": "interval",
                    "timezone": "Asia/Shanghai",
                    "request_key": request_key,
                    "confirm": False,
                },
            },
            ensure_ascii=False,
        )

    _mock_llm(
        monkeypatch,
        [
            invalid_arguments("xiaomi-bad-001"),
            invalid_arguments("xiaomi-bad-002"),
            json.dumps(
                {
                    "action": "final_answer",
                    "answer": "为您创建了名为“小米公司动态追踪”的订阅，订阅已生成。",
                },
                ensure_ascii=False,
            ),
        ],
    )
    result = run_agent("帮我建立一个关于小米公司的消息订阅", user)
    assert result["status"] == "FAILED"
    assert [step["status"] for step in result["state"]["steps"]] == [
        "INVALID_ARGUMENTS",
        "INVALID_ARGUMENTS",
    ]
    assert "本次操作未完成" in result["state"]["answer"]
    assert "为您创建" not in result["state"]["answer"]
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        ) == 1


def test_final_answer_without_tool_cannot_claim_created(monkeypatch) -> None:
    """未调用任何写工具却直接声称已创建订阅时，必须判失败且不落库。"""
    user = _user()
    _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "final_answer",
                    "answer": "已为您创建名为“小米公司动态追踪”的订阅，订阅已生成。",
                },
                ensure_ascii=False,
            )
        ],
    )
    result = run_agent("帮我建立一个关于小米公司的消息订阅", user)
    assert result["status"] == "FAILED"
    assert result["state"]["steps"] == []
    assert "本次操作未完成" in result["state"]["answer"]
    assert "已为您创建" not in result["state"]["answer"]
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        ) == 1


def test_delete_action_requires_confirmation_and_removes_subscription(monkeypatch) -> None:
    user = _user()
    subscription_id = _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "tool",
                    "tool": "subscription_manage",
                    "arguments": {
                        "action": "delete",
                        "subscription_id": subscription_id,
                        "confirm": True,
                    },
                }
            )
        ],
    )
    result = run_agent("帮我删除这个订阅", user)
    assert result["status"] == "WAITING_CONFIRMATION"
    pending = result["state"]["pending"]
    assert pending["tool"] == "subscription_manage"
    assert pending["arguments"]["action"] == "delete"
    assert pending["preview"]["action"] == "delete"
    with SessionLocal() as db:
        assert db.get(Subscription, subscription_id) is not None

    confirmed = run_agent("确认", user, conversation_id=result["conversation_id"])
    assert confirmed["status"] == "SUCCEEDED"
    assert confirmed["state"]["steps"][0]["status"] == "CONFIRMED"
    assert confirmed["state"]["steps"][0]["result_status"] == "OK"
    with SessionLocal() as db:
        assert db.get(Subscription, subscription_id) is None


def test_bare_action_payload_from_skill_example_is_inferred(monkeypatch) -> None:
    """模型照抄 SKILL.md 示例直接输出 arguments 时，应映射回对应工具而不是报格式异常。"""
    user = _user()
    source_id = _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "create",
                    "name": "小米公司动态追踪",
                    "query": "小米公司 最新新闻 产品发布 财报 股价",
                    "schedule_type": "interval",
                    "schedule_expr": "1d",
                    "timezone": "Asia/Shanghai",
                    "copy_delivery_from_subscription_id": None,
                    "request_key": "xiaomi-bare-action-001",
                    "confirm": False,
                },
                ensure_ascii=False,
            )
        ],
    )
    result = run_agent("帮我建立一个关于小米公司的消息订阅", user)
    assert result["status"] == "WAITING_CONFIRMATION"
    step = result["state"]["steps"][0]
    assert step["tool"] == "subscription_manage"
    assert step["status"] == "NEED_CONFIRMATION"
    assert step["arguments"]["action"] == "create"
    assert "copy_delivery_from_subscription_id" not in step["arguments"]
    assert result["state"]["pending"]["preview"]["name"] == "小米公司动态追踪"
    assert result["state"]["pending"]["preview"]["copied_from_subscription_id"] == source_id


def _api_headers(client: TestClient) -> tuple[dict[str, str], int]:
    username = f"agent_api_{uuid.uuid4().hex[:10]}"
    password = "agent-password-123"
    client.post("/api/v1/auth/register", json={"username": username, "password": password})
    login = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    token = login.json()["data"]["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return {"Authorization": f"Bearer {token}"}, me.json()["data"]["id"]


def test_agent_runs_api_and_user_isolation(monkeypatch) -> None:
    def forbidden(self, messages):
        raise AssertionError("UNSUPPORTED 路由不应调用模型")

    monkeypatch.setattr(LLMGateway, "complete_chat", forbidden)
    with TestClient(app) as client:
        headers_one, user_one = _api_headers(client)
        headers_two, _ = _api_headers(client)
        created = client.post(
            "/api/v1/agent/run",
            headers=headers_one,
            json={"message": "竞品对比一下小米和华为", "conversation_id": None, "confirm": False},
        )
        assert created.status_code == 200, created.text
        data = created.json()["data"]
        run_id = data["run_id"]
        assert data["status"] == "SUCCEEDED"
        assert data["intent"] == "UNSUPPORTED"

        own = client.get(f"/api/v1/agent-runs/{run_id}", headers=headers_one)
        assert own.status_code == 200
        assert own.json()["data"]["run_id"] == run_id

        other = client.get(f"/api/v1/agent-runs/{run_id}", headers=headers_two)
        assert other.status_code == 404
        assert other.json()["code"] == 40409

        listed = client.get(
            "/api/v1/agent-runs",
            headers=headers_one,
            params={"conversation_id": data["conversation_id"]},
        )
        assert listed.status_code == 200
        assert [item["run_id"] for item in listed.json()["data"]["items"]] == [run_id]
        assert user_one == data["user_id"]


def test_invalid_or_archived_conversation_rejected_without_run_record() -> None:
    owner = _user("agent_owner")
    other = _user("agent_other")
    active_id = _conversation(owner.id)
    archived_id = _conversation(owner.id, status="ARCHIVED")
    with SessionLocal() as db:
        before = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.user_id == owner.id))

    with pytest.raises(AppError) as other_error:
        run_agent("竞品对比", other, conversation_id=active_id)
    assert other_error.value.status_code == 404
    assert other_error.value.code == 40401

    with pytest.raises(AppError) as archived_error:
        run_agent("竞品对比", owner, conversation_id=archived_id)
    assert archived_error.value.status_code == 409
    assert archived_error.value.code == 40901

    with SessionLocal() as db:
        after = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.user_id == owner.id))
        assert after == before


def test_agent_corrects_daily_time_to_cron_before_confirmation(monkeypatch) -> None:
    """模型把“每天早上9点”误写成 interval 1d 时，Runtime 需纠偏为 cron 0 9 * * *。"""
    user = _user()
    source_id = _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "tool",
                    "tool": "subscription_manage",
                    "arguments": {
                        "action": "create",
                        "name": "新能源汽车行业动态订阅",
                        "query": "新能源汽车行业最新动态",
                        "schedule_type": "interval",
                        "schedule_expr": "1d",
                        "timezone": "Asia/Shanghai",
                        "copy_delivery_from_subscription_id": source_id,
                        "request_key": "agent-nev-9am-001",
                        "confirm": True,
                    },
                },
                ensure_ascii=False,
            )
        ],
    )
    result = run_agent(
        "帮我创建一个关于新能源汽车行业动态的订阅，每天早上9点推送。",
        user,
    )
    assert result["status"] == "WAITING_CONFIRMATION"
    pending = result["state"]["pending"]
    assert pending["arguments"]["schedule_type"] == "cron"
    assert pending["arguments"]["schedule_expr"] == "0 9 * * *"
    assert pending["preview"]["schedule_type"] == "cron"
    assert pending["preview"]["schedule_expr"] == "0 9 * * *"
    assert pending["preview"]["schedule_label"] == "每天 09:00"
    assert "每天 09:00" in result["state"]["answer"]
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count()).select_from(Subscription).where(Subscription.user_id == user.id)
        ) == 1

    confirmed = run_agent("确认", user, conversation_id=result["conversation_id"])
    assert confirmed["status"] == "SUCCEEDED"
    assert "已确认执行" in confirmed["state"]["answer"]
    assert "每天 09:00" in confirmed["state"]["answer"]
    step = confirmed["state"]["steps"][0]
    with SessionLocal() as db:
        created = db.get(Subscription, step["subscription_id"])
        assert created is not None
        assert created.schedule_type == "cron"
        assert created.schedule_expr == "0 9 * * *"
        next_run = created.next_run_at
        if next_run.tzinfo is None:
            next_run = next_run.replace(tzinfo=timezone.utc)
        local_next = next_run.astimezone(ZoneInfo("Asia/Shanghai"))
        assert (local_next.hour, local_next.minute) == (9, 0)
        assert local_next > datetime.now(timezone.utc)


def test_agent_corrects_updated_schedule_time(monkeypatch) -> None:
    user = _user()
    subscription_id = _subscription(user)
    _mock_llm(
        monkeypatch,
        [
            json.dumps(
                {
                    "action": "tool",
                    "tool": "subscription_manage",
                    "arguments": {
                        "action": "update",
                        "subscription_id": subscription_id,
                        "schedule_type": "interval",
                        "schedule_expr": "1d",
                        "confirm": True,
                    },
                },
                ensure_ascii=False,
            )
        ],
    )
    result = run_agent(
        "把这条订阅的推送时间改成每天早上9点。",
        user,
    )
    assert result["status"] == "WAITING_CONFIRMATION"
    pending = result["state"]["pending"]
    assert pending["arguments"]["schedule_type"] == "cron"
    assert pending["arguments"]["schedule_expr"] == "0 9 * * *"
    assert pending["preview"]["schedule_label"] == "每天 09:00"

    confirmed = run_agent("确认", user, conversation_id=result["conversation_id"])
    assert confirmed["status"] == "SUCCEEDED"
    with SessionLocal() as db:
        row = db.get(Subscription, subscription_id)
        assert row is not None
        assert row.schedule_type == "cron"
        assert row.schedule_expr == "0 9 * * *"


def test_get_agent_run_admin_can_read_other_users_run() -> None:
    user = _user()
    result = run_agent("竞品对比", user)
    admin = User(username=f"admin_{uuid.uuid4().hex[:8]}", role="ADMIN")
    fetched = get_agent_run(result["run_id"], user_id=-1, admin=True)
    assert fetched["run_id"] == result["run_id"]
    assert admin.role == "ADMIN"