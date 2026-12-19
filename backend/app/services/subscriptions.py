"""商业订阅、增量摘要运行、调度计算与投递状态管理。"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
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
            date_line = f"发布时间：{_date_label(published)}"
            lines.append(f"[{citation.get('index')}] {title}\n{date_line}\n{url}")
    return "\n".join(lines)[:15000]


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
                SubscriptionRun.status == "RUNNING",
            )
        )
        failed_delivery = db.scalar(
            select(SubscriptionRun).where(
                SubscriptionRun.subscription_id == subscription.id,
                SubscriptionRun.status == "DELIVERY_FAILED",
            )
        )
        planned_at = scheduled_at or (
            subscription.next_run_at if trigger_type == "SCHEDULED" else None
        )
        if trigger_type == "SCHEDULED":
            subscription.next_run_at = compute_next_run(
                subscription.schedule_type,
                subscription.schedule_expr,
                subscription.timezone,
            )
        if active is not None:
            db.commit()
            raise AppError(409, 40902, "订阅已有运行中的任务")
        if failed_delivery is not None:
            db.commit()
            raise AppError(409, 40902, "存在投递失败的摘要，请先重试投递")
        owner_id = subscription.user_id
        query = subscription.query_config["query"]
        lookback_days = subscription_lookback_days(subscription)
        seen_ids = _seen_document_ids(db, subscription.id)
        run = SubscriptionRun(
            subscription_id=subscription.id,
            scheduled_at=planned_at or utcnow(),
            trigger_type=trigger_type,
            status="RUNNING",
            cursor_json={"seen_document_ids": seen_ids, "document_ids": []},
        )
        db.add(run)
        db.commit()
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
            run.error = str(result.get("state", {}).get("errors", "摘要生成失败"))[:2000]
            run.finished_at = utcnow()
            db.commit()
            return run_dict(db, run)

        retrieve = result["state"].get("nodes", {}).get("retrieve", {})
        skill_result = retrieve.get("result", {})
        candidate_ids = [int(item) for item in skill_result.get("document_ids", [])]
        run.cursor_json = {
            "seen_document_ids": seen_ids,
            "document_ids": candidate_ids,
        }
        if not skill_result.get("count"):
            run.status = "NO_CHANGE"
            run.finished_at = utcnow()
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
        try:
            config = decrypt_config(subscription.delivery_config_ciphertext)
        except Exception:
            delivery.status = "FAILED"
            delivery.attempt_count += 1
            delivery.response_summary = "投递配置无法解密，请更新订阅投递配置"
            run.status = "DELIVERY_FAILED"
            run.error = delivery.response_summary
            run.finished_at = utcnow()
            db.commit()
            return run_dict(db, run)
        delivery.status = "SENDING"
        delivery.attempt_count += 1
        db.commit()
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
        run.error = None
        run.finished_at = utcnow()
        run.cursor_json = {
            "seen_document_ids": merged,
            "document_ids": candidates,
        }
        subscription.last_success_at = utcnow()
        db.commit()
        return run_dict(db, run)


def recover_interrupted_runs() -> None:
    """进程重启时把未确认的发送和半截运行标记为可重试失败。"""
    with SessionLocal() as db:
        sending = db.scalars(select(Delivery).where(Delivery.status == "SENDING")).all()
        for delivery in sending:
            delivery.status = "FAILED"
            delivery.response_summary = "进程重启，投递结果未确认，请人工核对后重试"
            run = db.get(SubscriptionRun, delivery.subscription_run_id)
            run.status = "DELIVERY_FAILED"
            run.error = delivery.response_summary
            run.finished_at = utcnow()
        running = db.scalars(select(SubscriptionRun).where(SubscriptionRun.status == "RUNNING")).all()
        for run in running:
            if run.status == "RUNNING":
                run.status = "FAILED"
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
