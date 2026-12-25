"""商业订阅、增量摘要运行、调度计算与投递状态管理。"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.base import utcnow
from app.db.models import Delivery, Subscription, SubscriptionRun, User, WorkflowRun
from app.services.notifications import (
    NotificationError,
    mask_webhook,
    send_feishu,
    validate_feishu_webhook,
)
from app.services.secret_box import decrypt_config, encrypt_config
from app.workflows.engine import run_workflow

_INTERVAL = re.compile(r"^(\d+)([smhd]?)$")
_INTERVAL_SECONDS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
TEST_TRIGGER = "TEST"
MAX_DELIVERY_ATTEMPTS = 10
_TEST_RATE_WINDOW_SECONDS = 60
_CITATION_MARK_RE = re.compile(r"\[(\d+)\]")
_EMPTY_DIGEST_MARKERS = (
    "无法提取",
    "无法概括",
    "无法总结",
    "无法生成",
    "无法形成",
    "无法提供",
    "没有发现",
    "未发现",
    "没有新增",
    "无新增",
    "无实质",
    "没有实质",
    "证据不足",
    "不足以",
    "无法确认",
    "没有可提取",
    "不包含实质",
)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _date_label(value: str | None) -> str:
    if not value:
        return "未知"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return "未知"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("无效的时区") from exc


def compute_next_run(
    schedule_type: str,
    schedule_expr: str,
    timezone_name: str,
    *,
    now: datetime | None = None,
) -> datetime:
    """计算下次 UTC 执行时间；interval 支持秒数及 30m/1h/1d。"""
    current = now or utcnow()
    zone = _zone(timezone_name)
    expression = schedule_expr.strip()
    if schedule_type == "interval":
        match = _INTERVAL.fullmatch(expression)
        if not match:
            raise ValueError("interval 应为秒数或 30m、1h、1d 等格式")
        seconds = int(match.group(1)) * _INTERVAL_SECONDS[match.group(2)]
        if not 60 <= seconds <= 31 * 86400:
            raise ValueError("interval 必须在 60 秒到 31 天之间")
        from datetime import timedelta

        return current + timedelta(seconds=seconds)
    if schedule_type == "cron":
        try:
            trigger = CronTrigger.from_crontab(expression, timezone=zone)
        except ValueError as exc:
            raise ValueError("cron 必须是有效的五字段表达式") from exc
        following = trigger.get_next_fire_time(None, current)
        if following is None:
            raise ValueError("cron 无法计算下次执行时间")
        return following.astimezone(timezone.utc)
    raise ValueError("schedule_type 仅支持 interval 或 cron")


def normalize_delivery(channel: str, config: dict[str, Any]) -> tuple[str, str]:
    if channel != "feishu":
        raise ValueError("MVP 当前仅支持 feishu")
    webhook = validate_feishu_webhook(str(config.get("webhook", "")))
    secret = str(config.get("secret", "")).strip()
    if len(secret) > 256:
        raise ValueError("飞书签名密钥过长")
    return encrypt_config({"webhook": webhook, "secret": secret}), mask_webhook(webhook)


def normalize_subscription_fields(
    name: str, query: str, lookback_days: int | None = 7
) -> tuple[str, str, int]:
    """校验并归一订阅名称、主题与资料时效天数（REST 与 Skill 共用）。"""
    title = str(name).strip()
    topic = " ".join(str(query).split())
    if not 1 <= len(title) <= 128 or not 2 <= len(topic) <= 500:
        raise ValueError("名称或订阅主题长度无效")
    try:
        lookback = int(7 if lookback_days is None else lookback_days)
    except (TypeError, ValueError) as exc:
        raise ValueError("资料时效天数无效") from exc
    if not 1 <= lookback <= 365:
        raise ValueError("资料时效天数必须在 1 到 365 天之间")
    return title, topic, lookback


def create_subscription(
    *,
    user: User,
    name: str,
    query: str,
    schedule_type: str,
    schedule_expr: str,
    timezone_name: str,
    delivery_channel: str,
    delivery_config: dict[str, Any],
    enabled: bool,
    lookback_days: int = 7,
) -> int:
    title = name.strip()
    topic = " ".join(query.split())
    if not 1 <= len(title) <= 128 or not 2 <= len(topic) <= 500:
        raise ValueError("名称或订阅主题长度无效")
    try:
        lookback = int(lookback_days)
    except (TypeError, ValueError) as exc:
        raise ValueError("资料时效天数无效") from exc
    if not 1 <= lookback <= 365:
        raise ValueError("资料时效天数必须在 1 到 365 天之间")
    next_run = (
        compute_next_run(schedule_type, schedule_expr, timezone_name) if enabled else None
    )
    ciphertext, _ = normalize_delivery(delivery_channel, delivery_config)
    with SessionLocal() as db:
        row = Subscription(
            user_id=user.id,
            name=title,
            topic_type="NEWS",
            query_config={"query": topic, "lookback_days": lookback},
            schedule_type=schedule_type,
            schedule_expr=schedule_expr.strip(),
            timezone=timezone_name,
            delivery_channel=delivery_channel,
            delivery_config_ciphertext=ciphertext,
            enabled=enabled,
            next_run_at=next_run,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id


def owned_subscription(db: Session, subscription_id: int, user_id: int) -> Subscription:
    row = db.get(Subscription, subscription_id)
    if row is None or row.user_id != user_id:
        raise AppError(404, 40408, "订阅不存在")
    return row


def delete_subscription(subscription_id: int, *, user_id: int) -> dict[str, Any]:
    """彻底删除订阅及其运行、投递记录；执行/发送中的任务需等待结束后再删。"""
    with SessionLocal() as db:
        row = db.get(Subscription, subscription_id)
        if row is None or row.user_id != user_id:
            raise AppError(404, 40408, "订阅不存在")
        active_run = db.scalar(
            select(SubscriptionRun.id)
            .where(
                SubscriptionRun.subscription_id == subscription_id,
                SubscriptionRun.status == "RUNNING",
            )
            .limit(1)
        )
        if active_run is not None:
            raise AppError(409, 40902, "订阅正在执行中，请稍后再删除")
        sending = db.scalar(
            select(Delivery.id)
            .where(
                Delivery.subscription_id == subscription_id,
                Delivery.status == "SENDING",
            )
            .limit(1)
        )
        if sending is not None:
            raise AppError(409, 40903, "订阅正在投递中，请稍后再删除")
        name = row.name
        db.execute(delete(Delivery).where(Delivery.subscription_id == subscription_id))
        db.execute(
            delete(SubscriptionRun).where(SubscriptionRun.subscription_id == subscription_id)
        )
        db.delete(row)
        db.commit()
        return {"subscription_id": subscription_id, "name": name, "deleted": True}


def subscription_dict(row: Subscription) -> dict[str, Any]:
    try:
        config = decrypt_config(row.delivery_config_ciphertext)
        target = mask_webhook(config["webhook"])
    except Exception:
        target = "配置不可用"
    return {
        "subscription_id": row.id,
        "name": row.name,
        "topic_type": row.topic_type,
        "query": row.query_config.get("query", ""),
        "lookback_days": subscription_lookback_days(row),
        "schedule_type": row.schedule_type,
        "schedule_expr": row.schedule_expr,
        "timezone": row.timezone,
        "delivery_channel": row.delivery_channel,
        "delivery_target": target,
        "enabled": row.enabled,
        "next_run_at": _iso(row.next_run_at),
        "last_success_at": _iso(row.last_success_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def subscription_lookback_days(row: Subscription) -> int:
    raw = (row.query_config or {}).get("lookback_days", 7)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 7
    return min(365, max(1, value))


def delivery_dict(row: Delivery | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "delivery_id": row.id,
        "subscription_id": row.subscription_id,
        "subscription_run_id": row.subscription_run_id,
        "channel": row.channel,
        "target_masked": row.target_masked,
        "status": row.status,
        "attempt_count": row.attempt_count,
        "response_summary": row.response_summary,
        "delivered_at": _iso(row.delivered_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def run_dict(db: Session, row: SubscriptionRun) -> dict[str, Any]:
    delivery = db.scalar(
        select(Delivery).where(Delivery.subscription_run_id == row.id)
    )
    return {
        "subscription_run_id": row.id,
        "subscription_id": row.subscription_id,
        "workflow_run_id": row.workflow_run_id,
        "scheduled_at": _iso(row.scheduled_at),
        "trigger_type": row.trigger_type,
        "status": row.status,
        "document_ids": row.cursor_json.get("document_ids", []),
        "diagnostics": row.cursor_json.get("diagnostics") or {},
        "error": row.error,
        "started_at": _iso(row.started_at),
        "finished_at": _iso(row.finished_at),
        "delivery": delivery_dict(delivery),
        "report": (delivery.payload_json.get("text") if delivery else None),
    }


def _seen_document_ids(db: Session, subscription_id: int) -> list[int]:
    previous = db.scalar(
        select(SubscriptionRun)
        .where(
            SubscriptionRun.subscription_id == subscription_id,
            SubscriptionRun.trigger_type != TEST_TRIGGER,
            SubscriptionRun.status.in_(["SUCCEEDED", "NO_CHANGE"]),
        )
        .order_by(SubscriptionRun.id.desc())
    )
    if previous is None:
        return []
    return [int(item) for item in previous.cursor_json.get("seen_document_ids", [])]


def _merge_ids(previous: list[int], new: list[int]) -> list[int]:
    merged = list(dict.fromkeys([*previous, *new]))
    return merged[-500:]


def _report_text(subscription: Subscription, run_id: int, result: dict[str, Any]) -> str:
    lines = [
        f"【订阅摘要】{subscription.name}",
        f"生成时间：{_iso(utcnow())}",
        f"订阅运行 ID：{run_id}",
        "",
        result["state"].get("answer", ""),
    ]
    citations = result["state"].get("citations", [])
    if citations:
        lines.extend(["", "资料来源："])
        for citation in citations:
            title = citation.get("title") or "未命名资料"
            url = citation.get("source_url") or "无公开链接"
            published = citation.get("publish_time")
            date_line = (
                f"发布时间：{_date_label(published)}"
                if published
                else "发布时间：未知（首次发现）"
            )
            lines.append(f"[{citation.get('index')}] {title}\n{date_line}\n{url}")
    return "\n".join(lines)[:15000]


def _is_substantive_digest(answer: Any, citations: Any) -> bool:
    """摘要是否包含至少一条可引用的具体事实；空话/拒答/无引用不推送。"""
    text = str(answer or "").strip()
    if len(text) < 12 or not isinstance(citations, list) or not citations:
        return False
    valid_indices: set[int] = set()
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        raw = citation.get("index")
        try:
            valid_indices.add(int(raw))
        except (TypeError, ValueError):
            continue
    cited_indices = {int(item) for item in _CITATION_MARK_RE.findall(text)}
    if not cited_indices or not (cited_indices & valid_indices):
        return False
    lead = text[:160]
    for marker in _EMPTY_DIGEST_MARKERS:
        position = lead.find(marker)
        if position < 0:
            continue
        tail = lead[position:]
        if not any(word in tail for word in ("但", "不过", "然而", "同时", "另有")):
            return False
    return True


def execute_subscription(
    subscription_id: int,
    *,
    user_id: int | None = None,
    trigger_type: str = "MANUAL",
    scheduled_at: datetime | None = None,
) -> dict[str, Any]:
    """执行一次订阅；推送失败只标记状态，不在此处重新分析。"""
    with SessionLocal() as db:
        subscription = db.get(Subscription, subscription_id)
        if subscription is None or (user_id is not None and subscription.user_id != user_id):
            raise AppError(404, 40408, "订阅不存在")
        if trigger_type == "SCHEDULED" and not subscription.enabled:
            raise AppError(409, 40902, "订阅已停用")
        active = db.scalar(
            select(SubscriptionRun).where(
                SubscriptionRun.subscription_id == subscription.id,
                SubscriptionRun.trigger_type != TEST_TRIGGER,
                SubscriptionRun.status == "RUNNING",
            )
        )
        failed_delivery = db.scalar(
            select(SubscriptionRun).where(
                SubscriptionRun.subscription_id == subscription.id,
                SubscriptionRun.trigger_type != TEST_TRIGGER,
                SubscriptionRun.status == "DELIVERY_FAILED",
            )
        )
        if active is not None:
            raise AppError(409, 40902, "订阅已有运行中的任务")
        if failed_delivery is not None:
            raise AppError(409, 40902, "存在投递失败的摘要，请先重试投递")
        planned_at = scheduled_at or (
            subscription.next_run_at if trigger_type == "SCHEDULED" else None
        )
        owner_id = subscription.user_id
        query = subscription.query_config["query"]
        lookback_days = subscription_lookback_days(subscription)
        seen_ids = _seen_document_ids(db, subscription.id)
        run = SubscriptionRun(
            subscription_id=subscription.id,
            scheduled_at=planned_at or utcnow(),
            trigger_type=trigger_type,
            status="RUNNING",
            # 活动运行唯一占坑：终态清空；唯一索引兜底并发手动/定时执行。
            active_key=str(subscription.id),
            cursor_json={"seen_document_ids": seen_ids, "document_ids": []},
        )
        db.add(run)
        if trigger_type == "SCHEDULED":
            subscription.next_run_at = compute_next_run(
                subscription.schedule_type,
                subscription.schedule_expr,
                subscription.timezone,
            )
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise AppError(409, 40902, "订阅已有运行中的任务或该时段已执行") from exc
        db.refresh(run)
        subscription_run_id = run.id

    try:
        result = run_workflow(
            "subscription_digest",
            message=query,
            user_id=owner_id,
            trace_id=f"subscription-{subscription_run_id}",
            input_data={"seen_document_ids": seen_ids, "lookback_days": lookback_days},
        )
    except Exception as exc:
        result = {"status": "FAILED", "state": {"errors": [{"error": str(exc)}]}}

    with SessionLocal() as db:
        run = db.get(SubscriptionRun, subscription_run_id)
        subscription = db.get(Subscription, subscription_id)
        if run is None or subscription is None:
            raise AppError(404, 40408, "订阅运行不存在")
        if result.get("run_id") is not None:
            run.workflow_run_id = result["run_id"]
        if result.get("status") != "SUCCEEDED":
            run.status = "FAILED"
            run.active_key = None
            run.error = str(result.get("state", {}).get("errors", "摘要生成失败"))[:2000]
            run.finished_at = utcnow()
            db.commit()
            return run_dict(db, run)

        retrieve = result["state"].get("nodes", {}).get("retrieve", {})
        skill_result = retrieve.get("result", {})
        candidate_ids = [int(item) for item in skill_result.get("document_ids", [])]
        diagnostics = (
            dict(skill_result.get("diagnostics"))
            if isinstance(skill_result.get("diagnostics"), dict)
            else {}
        )
        run.cursor_json = {
            "seen_document_ids": seen_ids,
            "document_ids": candidate_ids,
            "diagnostics": diagnostics,
        }
        if not skill_result.get("count"):
            run.status = "NO_CHANGE"
            run.active_key = None
            run.finished_at = utcnow()
            run.cursor_json = {
                "seen_document_ids": seen_ids,
                "document_ids": [],
                "diagnostics": {
                    **diagnostics,
                    "reason": "NO_FRESH_RELEVANT_DOCUMENTS",
                },
            }
            db.commit()
            return run_dict(db, run)

        citations = result["state"].get("citations", [])
        answer = result["state"].get("answer", "")
        if not _is_substantive_digest(answer, citations):
            # 候选资料检索成功，但模型没有给出可引用的实质新增：不生成飞书投递。
            run.status = "NO_CHANGE"
            run.active_key = None
            run.finished_at = utcnow()
            run.cursor_json = {
                "seen_document_ids": seen_ids,
                "document_ids": [],
                "diagnostics": {
                    **diagnostics,
                    "reason": "NO_SUBSTANTIVE_DIGEST",
                },
            }
            db.commit()
            return run_dict(db, run)

        report = _report_text(subscription, run.id, result)
        delivery = Delivery(
            subscription_id=subscription.id,
            subscription_run_id=run.id,
            channel=subscription.delivery_channel,
            target_masked=subscription_dict(subscription)["delivery_target"],
            payload_json={
                "text": report,
                "citations": result["state"].get("citations", []),
                "document_ids": candidate_ids,
            },
            status="PENDING",
            idempotency_key=f"subscription-run:{run.id}:digest",
            attempt_count=0,
        )
        db.add(delivery)
        db.commit()
        db.refresh(delivery)
        delivery_id = delivery.id
    return deliver_delivery(delivery_id)


def claim_delivery(delivery_id: int, *, now: datetime | None = None) -> str:
    """原子抢占投递发送权（CAS：仅 PENDING/FAILED 可进入 SENDING）。

    返回值：``CLAIMED``（抢占成功，attempt_count 已 +1）、``SUCCEEDED``
    （已成功投递，不应重发）、``SENDING``（另一请求正在发送）、
    ``FAILED``/``PENDING``（状态竞争窗口，调用方稍后重试）或 ``NOT_FOUND``。
    """
    with SessionLocal() as db:
        result = db.execute(
            update(Delivery)
            .where(
                Delivery.id == delivery_id,
                Delivery.status.in_(["PENDING", "FAILED"]),
            )
            .values(
                status="SENDING",
                attempt_count=Delivery.attempt_count + 1,
                updated_at=now or utcnow(),
            )
        )
        db.commit()
        if result.rowcount == 1:
            return "CLAIMED"
        status = db.scalar(select(Delivery.status).where(Delivery.id == delivery_id))
        return status or "NOT_FOUND"


def deliver_delivery(delivery_id: int, *, user_id: int | None = None) -> dict[str, Any]:
    """投递已保存报告；成功后才推进已推送文档游标。"""
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        if delivery is None:
            raise AppError(404, 40410, "投递记录不存在")
        subscription = db.get(Subscription, delivery.subscription_id)
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        if subscription is None or run is None or (
            user_id is not None and subscription.user_id != user_id
        ):
            raise AppError(404, 40410, "投递记录不存在")
        if delivery.status == "SUCCEEDED":
            return run_dict(db, run)
        if run.status == "SUCCEEDED":
            raise AppError(409, 40903, "该订阅运行已经完成")
        subscription_id = subscription.id
        subscription_run_id = run.id

    claim = claim_delivery(delivery_id)
    if claim == "NOT_FOUND":
        raise AppError(404, 40410, "投递记录不存在")
    if claim == "SUCCEEDED":
        with SessionLocal() as db:
            run = db.get(SubscriptionRun, subscription_run_id)
            return run_dict(db, run)
    if claim == "SENDING":
        raise AppError(409, 40903, "投递正在发送中")
    if claim != "CLAIMED":
        raise AppError(409, 40903, "投递状态正在变化，请稍后重试")

    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        subscription = db.get(Subscription, subscription_id)
        run = db.get(SubscriptionRun, subscription_run_id)
        if delivery is None or subscription is None or run is None:
            raise AppError(404, 40410, "投递记录不存在")
        try:
            config = decrypt_config(subscription.delivery_config_ciphertext)
        except Exception:
            delivery.status = "FAILED"
            delivery.response_summary = "投递配置无法解密，请更新订阅投递配置"
            run.status = "DELIVERY_FAILED"
            run.active_key = None
            run.error = delivery.response_summary
            run.finished_at = utcnow()
            db.commit()
            return run_dict(db, run)
        report = delivery.payload_json["text"]

    try:
        response = send_feishu(
            config["webhook"], report, secret=config.get("secret", "")
        )
    except (NotificationError, ValueError) as exc:
        error = str(exc)[:500]
        with SessionLocal() as db:
            delivery = db.get(Delivery, delivery_id)
            run = db.get(SubscriptionRun, delivery.subscription_run_id)
            delivery.status = "FAILED"
            delivery.response_summary = error
            run.status = "DELIVERY_FAILED"
            run.active_key = None
            run.error = error
            run.finished_at = utcnow()
            db.commit()
            return run_dict(db, run)

    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        subscription = db.get(Subscription, delivery.subscription_id)
        previous = [int(item) for item in run.cursor_json.get("seen_document_ids", [])]
        candidates = [int(item) for item in run.cursor_json.get("document_ids", [])]
        merged = _merge_ids(previous, candidates)
        delivery.status = "SUCCEEDED"
        delivery.response_summary = response
        delivery.delivered_at = utcnow()
        run.status = "SUCCEEDED"
        run.active_key = None
        run.error = None
        run.finished_at = utcnow()
        next_cursor = {
            "seen_document_ids": merged,
            "document_ids": candidates,
        }
        if run.cursor_json.get("diagnostics"):
            next_cursor["diagnostics"] = run.cursor_json["diagnostics"]
        run.cursor_json = next_cursor
        subscription.last_success_at = utcnow()
        db.commit()
        return run_dict(db, run)


def _test_message_text(subscription: Subscription) -> str:
    return (
        f"【订阅测试】{subscription.name}\n"
        f"发送时间：{_iso(utcnow())}\n"
        "这是一条连通性测试消息，不含分析内容。"
    )


def deliver_test_delivery(delivery_id: int) -> dict[str, Any] | None:
    """发送一条测试投递（trigger_type=TEST 的合成运行，不影响订阅游标）。"""
    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        if delivery is None:
            raise AppError(404, 40410, "投递记录不存在")
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        subscription = db.get(Subscription, delivery.subscription_id)
        if (
            run is None
            or subscription is None
            or run.trigger_type != TEST_TRIGGER
        ):
            raise AppError(404, 40410, "投递记录不存在")

    claim = claim_delivery(delivery_id)
    if claim == "SUCCEEDED":
        with SessionLocal() as db:
            return delivery_dict(db.get(Delivery, delivery_id))
    if claim == "SENDING":
        raise AppError(409, 40903, "投递正在发送中")
    if claim != "CLAIMED":
        raise AppError(409, 40903, "投递状态正在变化，请稍后重试")

    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        subscription = db.get(Subscription, delivery.subscription_id)
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        try:
            config = decrypt_config(subscription.delivery_config_ciphertext)
        except Exception:
            delivery.status = "FAILED"
            delivery.response_summary = "投递配置无法解密，请更新订阅投递配置"
            run.status = "DELIVERY_FAILED"
            run.error = delivery.response_summary
            run.finished_at = utcnow()
            db.commit()
            return delivery_dict(delivery)
        report = delivery.payload_json["text"]

    try:
        response = send_feishu(
            config["webhook"], report, secret=config.get("secret", "")
        )
    except (NotificationError, ValueError) as exc:
        error = str(exc)[:500]
        with SessionLocal() as db:
            delivery = db.get(Delivery, delivery_id)
            run = db.get(SubscriptionRun, delivery.subscription_run_id)
            delivery.status = "FAILED"
            delivery.response_summary = error
            run.status = "DELIVERY_FAILED"
            run.error = error
            run.finished_at = utcnow()
            db.commit()
            return delivery_dict(delivery)

    with SessionLocal() as db:
        delivery = db.get(Delivery, delivery_id)
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        delivery.status = "SUCCEEDED"
        delivery.response_summary = response
        delivery.delivered_at = utcnow()
        run.status = "SUCCEEDED"
        run.error = None
        run.finished_at = utcnow()
        db.commit()
        return delivery_dict(delivery)


def send_test_message(
    subscription_id: int, *, user_id: int, request_key: str
) -> dict[str, Any]:
    """创建并发送固定模板测试消息；同 request_key 幂等、同订阅 60 秒冷却。"""
    key = f"subscription-test:{subscription_id}:{request_key}"
    with SessionLocal() as db:
        subscription = db.get(Subscription, subscription_id)
        if subscription is None or subscription.user_id != user_id:
            return {"status": "NOT_FOUND", "message": "订阅不存在", "delivery": None}
        existing = db.scalar(select(Delivery).where(Delivery.idempotency_key == key))
        if existing is not None:
            return {
                "status": "OK",
                "message": "已存在相同 request_key 的测试投递，未重复发送",
                "delivery": delivery_dict(existing),
            }
        cutoff = utcnow() - timedelta(seconds=_TEST_RATE_WINDOW_SECONDS)
        recent = db.scalar(
            select(Delivery.id)
            .where(
                Delivery.subscription_id == subscription.id,
                Delivery.idempotency_key.like(f"subscription-test:{subscription.id}:%"),
                Delivery.created_at >= cutoff,
            )
            .limit(1)
        )
        if recent is not None:
            return {
                "status": "RATE_LIMITED",
                "message": "同一订阅 60 秒内只能发送一次测试消息，请稍后再试",
                "delivery": None,
            }
        template = _test_message_text(subscription)
        run = SubscriptionRun(
            subscription_id=subscription.id,
            scheduled_at=utcnow(),
            trigger_type=TEST_TRIGGER,
            status="RUNNING",
            cursor_json={"seen_document_ids": [], "document_ids": [], "test": True},
        )
        db.add(run)
        db.flush()
        delivery = Delivery(
            subscription_id=subscription.id,
            subscription_run_id=run.id,
            channel=subscription.delivery_channel,
            target_masked=subscription_dict(subscription)["delivery_target"],
            payload_json={"text": template, "citations": [], "document_ids": []},
            status="PENDING",
            idempotency_key=key,
            attempt_count=0,
        )
        db.add(delivery)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(Delivery).where(Delivery.idempotency_key == key))
            if existing is not None:
                return {
                    "status": "OK",
                    "message": "已存在相同 request_key 的测试投递，未重复发送",
                    "delivery": delivery_dict(existing),
                }
            raise
        db.refresh(delivery)
        delivery_id = delivery.id
    sent = deliver_test_delivery(delivery_id)
    return {"status": "OK", "message": "测试消息已发送", "delivery": sent}


def recover_interrupted_runs() -> None:
    """进程重启时把未确认的发送和半截运行标记为可重试失败。"""
    with SessionLocal() as db:
        sending = db.scalars(select(Delivery).where(Delivery.status == "SENDING")).all()
        for delivery in sending:
            delivery.status = "FAILED"
            delivery.response_summary = "进程重启，投递结果未确认，请人工核对后重试"
            run = db.get(SubscriptionRun, delivery.subscription_run_id)
            run.status = "DELIVERY_FAILED"
            run.active_key = None
            run.error = delivery.response_summary
            run.finished_at = utcnow()
        running = db.scalars(select(SubscriptionRun).where(SubscriptionRun.status == "RUNNING")).all()
        for run in running:
            if run.status == "RUNNING":
                run.status = "FAILED"
                run.active_key = None
                run.error = "进程重启导致运行中断"
                run.finished_at = utcnow()
                if run.workflow_run_id is not None:
                    workflow_run = db.get(WorkflowRun, run.workflow_run_id)
                    if workflow_run is not None and workflow_run.status == "RUNNING":
                        workflow_run.status = "FAILED"
                        workflow_run.finished_at = utcnow()
        db.commit()


def due_subscription_ids(now: datetime | None = None) -> list[int]:
    current = now or utcnow()
    with SessionLocal() as db:
        return list(
            db.scalars(
                select(Subscription.id)
                .where(
                    Subscription.enabled.is_(True),
                    Subscription.next_run_at.is_not(None),
                    Subscription.next_run_at <= current,
                )
                .order_by(Subscription.next_run_at)
                .limit(20)
            ).all()
        )
