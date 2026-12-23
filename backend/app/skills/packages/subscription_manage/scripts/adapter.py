"""subscription_manage Skill：当前用户的订阅查询与受确认保护的写操作。

安全边界：入参不接收 Webhook/签名密钥；创建时只复制本人既有订阅的加密
投递配置；所有输出只包含末 4 位掩码；写操作在 confirm=true 前只返回预览。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Delivery, Subscription, SubscriptionRun
from app.services.schedule import format_schedule
from app.services.secret_box import decrypt_config
from app.services.subscriptions import (
    compute_next_run,
    delete_subscription,
    normalize_subscription_fields,
    subscription_dict,
    subscription_lookback_days,
)
from app.skills.base import SkillContext

_UPDATE_FIELDS = (
    "name",
    "query",
    "schedule_type",
    "schedule_expr",
    "timezone",
    "lookback_days",
    "enabled",
)


def _result(
    status: str,
    message: str,
    *,
    subscription: dict[str, Any] | None = None,
    subscriptions: list[dict[str, Any]] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "subscription": subscription,
        "subscriptions": subscriptions or [],
        "preview": preview,
    }


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _owned(db, subscription_id: Any, user_id: int) -> Subscription | None:
    try:
        key = int(subscription_id)
    except (TypeError, ValueError):
        return None
    return db.scalar(
        select(Subscription).where(
            Subscription.id == key, Subscription.user_id == user_id
        )
    )


def _has_usable_delivery(row: Subscription) -> bool:
    try:
        config = decrypt_config(row.delivery_config_ciphertext)
        return bool(config.get("webhook"))
    except Exception:
        return False


def _find_request_key(db, user_id: int, request_key: str | None) -> Subscription | None:
    if not request_key:
        return None
    return db.scalar(
        select(Subscription).where(
            Subscription.user_id == user_id,
            Subscription.request_key == request_key,
        )
    )


def _handle_list(context: SkillContext) -> dict[str, Any]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Subscription)
            .where(Subscription.user_id == context.user_id)
            .order_by(Subscription.id.desc())
        ).all()
        return _result(
            "OK",
            f"共 {len(rows)} 条订阅",
            subscriptions=[subscription_dict(row) for row in rows],
        )


def _handle_get(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    with SessionLocal() as db:
        row = _owned(db, args.get("subscription_id"), context.user_id or 0)
        if row is None:
            return _result("NOT_FOUND", "订阅不存在")
        return _result("OK", "订阅详情", subscription=subscription_dict(row))


def _handle_create(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    user_id = context.user_id or 0
    try:
        title, topic, lookback = normalize_subscription_fields(
            args["name"], args["query"], args.get("lookback_days", 7)
        )
        schedule_type = str(args["schedule_type"])
        schedule_expr = str(args["schedule_expr"]).strip()
        timezone_name = str(args.get("timezone") or "Asia/Shanghai").strip()
        if schedule_type not in {"interval", "cron"}:
            raise ValueError("schedule_type 仅支持 interval 或 cron")
        computed_next = compute_next_run(schedule_type, schedule_expr, timezone_name)
    except (KeyError, TypeError, ValueError) as exc:
        return _result("INVALID", str(exc))
    enabled = bool(args.get("enabled", True))
    next_run_at = computed_next if enabled else None
    request_key = args.get("request_key")
    if request_key is not None:
        request_key = str(request_key).strip() or None
        if request_key is not None and not 8 <= len(request_key) <= 64:
            return _result("INVALID", "request_key 长度应为 8 到 64 个字符")

    with SessionLocal() as db:
        existing = _find_request_key(db, user_id, request_key)
        if existing is not None:
            return _result(
                "OK",
                "request_key 已存在，返回既有订阅",
                subscription=subscription_dict(existing),
            )
        copy_id = args.get("copy_delivery_from_subscription_id")
        source: Subscription | None = None
        if copy_id is not None:
            source = _owned(db, copy_id, user_id)
            if source is None:
                return _result("NOT_FOUND", "投递目标来源订阅不存在或不属于当前用户")
            if not _has_usable_delivery(source):
                return _result(
                    "NEED_DELIVERY_TARGET",
                    "来源订阅的投递配置不可用，请先在订阅推送页重新配置 Webhook",
                )
        else:
            candidates = db.scalars(
                select(Subscription)
                .where(Subscription.user_id == user_id)
                .order_by(Subscription.id.desc())
            ).all()
            source = next(
                (row for row in candidates if _has_usable_delivery(row)), None
            )
            if source is None:
                return _result(
                    "NEED_DELIVERY_TARGET",
                    "当前账号没有可用投递目标，请先在订阅推送页配置 Webhook",
                )
        schedule_label = format_schedule(schedule_type, schedule_expr)
        preview = {
            "action": "create",
            "name": title,
            "query": topic,
            "schedule_type": schedule_type,
            "schedule_expr": schedule_expr,
            "schedule_label": schedule_label,
            "timezone": timezone_name,
            "lookback_days": lookback,
            "enabled": enabled,
            "next_run_at": _iso(next_run_at),
            "delivery_channel": source.delivery_channel,
            "delivery_target": subscription_dict(source)["delivery_target"],
            "copied_from_subscription_id": source.id,
            "request_key": request_key,
        }
        if args.get("confirm") is not True:
            return _result(
                "NEED_CONFIRMATION",
                f"创建订阅前请确认预览：{title}，{schedule_label}（{timezone_name}）；"
                "确认后传 confirm=true",
                preview=preview,
            )
        row = Subscription(
            user_id=user_id,
            name=title,
            topic_type="NEWS",
            query_config={"query": topic, "lookback_days": lookback},
            schedule_type=schedule_type,
            schedule_expr=schedule_expr,
            timezone=timezone_name,
            delivery_channel=source.delivery_channel,
            delivery_config_ciphertext=source.delivery_config_ciphertext,
            enabled=enabled,
            request_key=request_key,
            next_run_at=next_run_at,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = _find_request_key(db, user_id, request_key)
            if existing is not None:
                return _result(
                    "OK",
                    "request_key 已存在，返回既有订阅",
                    subscription=subscription_dict(existing),
                )
            return _result("INVALID", "创建订阅失败：请求冲突，请重试")
        db.refresh(row)
        return _result(
            "OK",
            f"订阅已创建：{schedule_label}（{timezone_name}）",
            subscription=subscription_dict(row),
            preview=preview,
        )


def _handle_update(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    if args.get("copy_delivery_from_subscription_id") is not None:
        return _result(
            "INVALID", "update 不支持修改投递目标；更换 Webhook 请在订阅推送页操作"
        )
    with SessionLocal() as db:
        row = _owned(db, args.get("subscription_id"), context.user_id or 0)
        if row is None:
            return _result("NOT_FOUND", "订阅不存在")
        provided = {
            key: args[key]
            for key in _UPDATE_FIELDS
            if key in args and args[key] is not None
        }
        if not provided:
            return _result("INVALID", "update 至少需要提供一个可修改字段")

        before = subscription_dict(row)
        changes: dict[str, Any] = {}
        new_name = row.name
        new_query = before["query"]
        old_lookback = subscription_lookback_days(row)
        new_lookback = old_lookback
        new_sched_type = row.schedule_type
        new_sched_expr = row.schedule_expr
        new_tz = row.timezone
        new_enabled = row.enabled
        try:
            if "name" in provided:
                new_name = str(provided["name"]).strip()
                if not 1 <= len(new_name) <= 128:
                    raise ValueError("订阅名称长度应为 1 到 128 个字符")
                if new_name != row.name:
                    changes["name"] = {"before": row.name, "after": new_name}
            if "query" in provided:
                new_query = " ".join(str(provided["query"]).split())
                if not 2 <= len(new_query) <= 500:
                    raise ValueError("订阅主题长度应为 2 到 500 个字符")
                if new_query != before["query"]:
                    changes["query"] = {"before": before["query"], "after": new_query}
            if "lookback_days" in provided:
                new_lookback = int(provided["lookback_days"])
                if not 1 <= new_lookback <= 365:
                    raise ValueError("资料时效天数必须在 1 到 365 天之间")
                if new_lookback != old_lookback:
                    changes["lookback_days"] = {
                        "before": old_lookback,
                        "after": new_lookback,
                    }
            if "schedule_type" in provided:
                new_sched_type = str(provided["schedule_type"])
                if new_sched_type not in {"interval", "cron"}:
                    raise ValueError("schedule_type 仅支持 interval 或 cron")
            if "schedule_expr" in provided:
                new_sched_expr = str(provided["schedule_expr"]).strip()
                if not new_sched_expr:
                    raise ValueError("schedule_expr 不能为空")
            if "timezone" in provided:
                new_tz = str(provided["timezone"]).strip()
            if "enabled" in provided:
                new_enabled = bool(provided["enabled"])
            computed_next = compute_next_run(new_sched_type, new_sched_expr, new_tz)
        except (TypeError, ValueError) as exc:
            return _result("INVALID", str(exc))

        schedule_changed = (
            new_sched_type,
            new_sched_expr,
            new_tz,
        ) != (row.schedule_type, row.schedule_expr, row.timezone)
        if schedule_changed:
            changes["schedule"] = {
                "before": {
                    "schedule_type": row.schedule_type,
                    "schedule_expr": row.schedule_expr,
                    "timezone": row.timezone,
                },
                "after": {
                    "schedule_type": new_sched_type,
                    "schedule_expr": new_sched_expr,
                    "timezone": new_tz,
                },
            }
        if new_enabled != row.enabled:
            changes["enabled"] = {"before": row.enabled, "after": new_enabled}
        if not changes:
            return _result("OK", "没有需要修改的字段", subscription=before)

        if schedule_changed or new_enabled != row.enabled:
            next_run = computed_next if new_enabled else None
        else:
            next_run = row.next_run_at
        schedule_label = format_schedule(new_sched_type, new_sched_expr)
        preview = {
            "action": "update",
            "subscription_id": row.id,
            "changes": changes,
            "schedule_label": schedule_label,
            "next_run_at": _iso(next_run),
        }
        if args.get("confirm") is not True:
            return _result(
                "NEED_CONFIRMATION",
                f"修改订阅前请确认预览：{schedule_label}（{new_tz}）；确认后传 confirm=true",
                subscription=before,
                preview=preview,
            )
        row.name = new_name
        query_config = dict(row.query_config or {})
        query_config["query"] = new_query
        query_config["lookback_days"] = new_lookback
        row.query_config = query_config
        row.schedule_type = new_sched_type
        row.schedule_expr = new_sched_expr
        row.timezone = new_tz
        row.enabled = new_enabled
        row.next_run_at = next_run
        db.commit()
        db.refresh(row)
        return _result(
            "OK",
            f"订阅已更新：{schedule_label}（{new_tz}）",
            subscription=subscription_dict(row),
            preview=preview,
        )


def _handle_set_enabled(
    args: dict[str, Any],
    context: SkillContext,
    *,
    enabled_override: bool | None = None,
) -> dict[str, Any]:
    if enabled_override is None:
        enabled = args.get("enabled")
        if not isinstance(enabled, bool):
            return _result("INVALID", "set_enabled 需要布尔值 enabled")
        action = "set_enabled"
    else:
        enabled = enabled_override
        action = "disable"
    with SessionLocal() as db:
        row = _owned(db, args.get("subscription_id"), context.user_id or 0)
        if row is None:
            return _result("NOT_FOUND", "订阅不存在")
        try:
            computed_next = compute_next_run(
                row.schedule_type, row.schedule_expr, row.timezone
            )
        except ValueError as exc:
            return _result("INVALID", str(exc))
        next_run_at = computed_next if enabled else None
        preview = {
            "action": action,
            "subscription_id": row.id,
            "enabled": {"before": row.enabled, "after": enabled},
            "next_run_at": _iso(next_run_at),
        }
        if args.get("confirm") is not True:
            return _result(
                "NEED_CONFIRMATION",
                "变更订阅启停前请确认预览内容，确认后传 confirm=true",
                subscription=subscription_dict(row),
                preview=preview,
            )
        row.enabled = enabled
        row.next_run_at = next_run_at
        db.commit()
        db.refresh(row)
        return _result(
            "OK",
            "订阅已启用" if enabled else "订阅已停用",
            subscription=subscription_dict(row),
            preview=preview,
        )


def _handle_delete(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    user_id = context.user_id or 0
    with SessionLocal() as db:
        row = _owned(db, args.get("subscription_id"), user_id)
        if row is None:
            return _result("NOT_FOUND", "订阅不存在")
        active_run = db.scalar(
            select(SubscriptionRun.id)
            .where(
                SubscriptionRun.subscription_id == row.id,
                SubscriptionRun.status == "RUNNING",
            )
            .limit(1)
        )
        if active_run is not None:
            return _result("INVALID", "订阅正在执行中，请稍后再删除")
        sending = db.scalar(
            select(Delivery.id)
            .where(
                Delivery.subscription_id == row.id,
                Delivery.status == "SENDING",
            )
            .limit(1)
        )
        if sending is not None:
            return _result("INVALID", "订阅正在投递中，请稍后再删除")
        preview = {
            "action": "delete",
            "subscription_id": row.id,
            "name": row.name,
            "query": subscription_dict(row)["query"],
            "schedule_type": row.schedule_type,
            "schedule_expr": row.schedule_expr,
            "warning": "将同时删除该订阅的全部运行与投递记录，且不可恢复",
        }
        if args.get("confirm") is not True:
            return _result(
                "NEED_CONFIRMATION",
                "删除订阅前请确认预览内容，确认后传 confirm=true",
                subscription=subscription_dict(row),
                preview=preview,
            )
        subscription_id, name = row.id, row.name
    try:
        delete_subscription(subscription_id, user_id=user_id)
    except AppError as exc:
        if exc.status_code == 404:
            return _result("NOT_FOUND", exc.message)
        return _result("INVALID", exc.message)
    return _result("OK", f"订阅“{name}”已删除", preview=preview)


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    if context.user_id is None:
        return _result("INVALID", "需要登录用户身份")
    action = arguments.get("action")
    try:
        if action == "list":
            return _handle_list(context)
        if action == "get":
            return _handle_get(arguments, context)
        if action == "create":
            return _handle_create(arguments, context)
        if action == "update":
            return _handle_update(arguments, context)
        if action == "set_enabled":
            return _handle_set_enabled(arguments, context)
        if action == "disable":
            return _handle_set_enabled(arguments, context, enabled_override=False)
        if action == "delete":
            return _handle_delete(arguments, context)
    except AppError as exc:
        if exc.status_code == 404:
            return _result("NOT_FOUND", exc.message)
        return _result("INVALID", exc.message)
    return _result("INVALID", f"不支持的 action：{action}")