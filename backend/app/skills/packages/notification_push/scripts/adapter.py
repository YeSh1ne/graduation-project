"""notification_push Skill：测试消息、失败重试与投递记录查询。

安全边界：入参不接收 Webhook、签名密钥、任意文本或接收人；只能操作
context.user_id 名下的订阅与投递记录；发送复用 claim_delivery CAS。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import Delivery, Subscription, SubscriptionRun
from app.services.subscriptions import (
    MAX_DELIVERY_ATTEMPTS,
    TEST_TRIGGER,
    deliver_delivery,
    deliver_test_delivery,
    delivery_dict,
    send_test_message,
    subscription_dict,
)
from app.skills.base import SkillContext


def _result(
    status: str,
    message: str,
    *,
    delivery: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "delivery": delivery,
        "preview": preview,
    }


def _owned_delivery(db, delivery_id: Any, user_id: int) -> Delivery | None:
    try:
        key = int(delivery_id)
    except (TypeError, ValueError):
        return None
    return db.scalar(
        select(Delivery)
        .join(Subscription, Subscription.id == Delivery.subscription_id)
        .where(Delivery.id == key, Subscription.user_id == user_id)
    )


def _handle_send_test(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    subscription_id = args.get("subscription_id")
    request_key = str(args.get("request_key", "")).strip()
    if subscription_id is None or not 8 <= len(request_key) <= 64:
        return _result("INVALID", "send_test 需要 subscription_id 与 8-64 字符的 request_key")
    user_id = context.user_id or 0
    with SessionLocal() as db:
        subscription = db.scalar(
            select(Subscription).where(
                Subscription.id == int(subscription_id),
                Subscription.user_id == user_id,
            )
        )
        if subscription is None:
            return _result("NOT_FOUND", "订阅不存在")
        preview = {
            "action": "send_test",
            "subscription_id": subscription.id,
            "subscription_name": subscription.name,
            "delivery_channel": subscription.delivery_channel,
            "delivery_target": subscription_dict(subscription)["delivery_target"],
            "request_key": request_key,
            "content_kind": "固定测试模板（不含分析内容）",
        }
    if args.get("confirm") is not True:
        return _result(
            "NEED_CONFIRMATION",
            "发送测试消息前请确认预览内容，确认后传 confirm=true",
            preview=preview,
        )
    outcome = send_test_message(
        int(subscription_id), user_id=user_id, request_key=request_key
    )
    return _result(
        outcome["status"],
        outcome["message"],
        delivery=outcome.get("delivery"),
    )


def _handle_retry_delivery(
    args: dict[str, Any], context: SkillContext
) -> dict[str, Any]:
    if args.get("delivery_id") is None:
        return _result("INVALID", "retry_delivery 需要 delivery_id")
    user_id = context.user_id or 0
    with SessionLocal() as db:
        delivery = _owned_delivery(db, args.get("delivery_id"), user_id)
        if delivery is None:
            return _result("NOT_FOUND", "投递记录不存在")
        run = db.get(SubscriptionRun, delivery.subscription_run_id)
        view = delivery_dict(delivery)
        if delivery.status == "SUCCEEDED":
            return _result("ALREADY_DELIVERED", "该投递已成功，无需重试", delivery=view)
        if delivery.status == "SENDING":
            return _result("IN_PROGRESS", "投递正在发送中", delivery=view)
        if delivery.attempt_count >= MAX_DELIVERY_ATTEMPTS:
            return _result(
                "ATTEMPT_LIMIT",
                "投递尝试次数已达上限，请人工检查投递配置",
                delivery=view,
            )
        if delivery.status != "FAILED" or run is None or run.status != "DELIVERY_FAILED":
            return _result("INVALID", "当前投递状态不可重试", delivery=view)
        is_test = run.trigger_type == TEST_TRIGGER
        preview = {
            "action": "retry_delivery",
            "delivery_id": delivery.id,
            "subscription_id": delivery.subscription_id,
            "channel": delivery.channel,
            "target_masked": delivery.target_masked,
            "attempt_count": delivery.attempt_count,
            "status": delivery.status,
            "is_test_delivery": is_test,
        }
    if args.get("confirm") is not True:
        return _result(
            "NEED_CONFIRMATION",
            "重试投递前请确认预览内容，确认后传 confirm=true",
            preview=preview,
        )
    delivery_id = int(args["delivery_id"])
    try:
        if is_test:
            updated = deliver_test_delivery(delivery_id)
            if updated is not None and updated.get("status") == "FAILED":
                return _result(
                    "INVALID",
                    f"重新投递失败：{updated.get('response_summary') or '未知错误'}",
                    delivery=updated,
                )
            return _result("OK", "失败的测试消息已重新投递", delivery=updated)
        run_result = deliver_delivery(delivery_id, user_id=user_id)
        current_delivery = run_result.get("delivery")
        if run_result.get("status") == "DELIVERY_FAILED" or (
            current_delivery is not None and current_delivery.get("status") == "FAILED"
        ):
            return _result(
                "INVALID",
                f"重新投递失败：{run_result.get('error') or '未知错误'}",
                delivery=current_delivery,
            )
        return _result(
            "OK", "失败的报告已重新投递", delivery=current_delivery
        )
    except AppError as exc:
        with SessionLocal() as db:
            current = db.get(Delivery, delivery_id)
            view = delivery_dict(current)
        if exc.code == 40903 and "发送中" in exc.message:
            return _result("IN_PROGRESS", exc.message, delivery=view)
        if exc.code == 40903 and "已经完成" in exc.message:
            return _result("ALREADY_DELIVERED", exc.message, delivery=view)
        return _result("INVALID", exc.message, delivery=view)


def _handle_get_delivery(args: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    if args.get("delivery_id") is None:
        return _result("INVALID", "get_delivery 需要 delivery_id")
    with SessionLocal() as db:
        delivery = _owned_delivery(db, args.get("delivery_id"), context.user_id or 0)
        if delivery is None:
            return _result("NOT_FOUND", "投递记录不存在")
        return _result("OK", "投递记录详情", delivery=delivery_dict(delivery))


def run(arguments: dict[str, Any], context: SkillContext) -> dict[str, Any]:
    if context.user_id is None:
        return _result("INVALID", "需要登录用户身份")
    action = arguments.get("action")
    if action == "send_test":
        return _handle_send_test(arguments, context)
    if action == "retry_delivery":
        return _handle_retry_delivery(arguments, context)
    if action == "get_delivery":
        return _handle_get_delivery(arguments, context)
    return _result("INVALID", f"不支持的 action：{action}")