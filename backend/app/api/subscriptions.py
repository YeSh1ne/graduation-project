"""商业订阅、手动执行、运行历史与第三方投递接口。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.errors import AppError
from app.core.rate_limit import enforce_api_rate_limit
from app.core.responses import ok
from app.db.models import Delivery, Subscription, SubscriptionRun, User
from app.db.session import get_db
from app.services.subscriptions import (
    TEST_TRIGGER,
    compute_next_run,
    create_subscription,
    delete_subscription,
    deliver_delivery,
    delivery_dict,
    execute_subscription,
    normalize_delivery,
    owned_subscription,
    run_dict,
    subscription_dict,
)

router = APIRouter(prefix="/api/v1", tags=["subscriptions"])


class DeliveryInput(BaseModel):
    webhook: str = Field(min_length=20, max_length=2048)
    secret: str = Field(default="", max_length=256)


class SubscriptionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=2, max_length=500)
    schedule_type: Literal["interval", "cron"] = "interval"
    schedule_expr: str = Field(default="1d", min_length=1, max_length=128)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    delivery_channel: Literal["feishu"] = "feishu"
    delivery: DeliveryInput
    enabled: bool = True
    lookback_days: int = Field(default=7, ge=1, le=365)


class SubscriptionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    query: str | None = Field(default=None, min_length=2, max_length=500)
    schedule_type: Literal["interval", "cron"] | None = None
    schedule_expr: str | None = Field(default=None, min_length=1, max_length=128)
    timezone: str | None = Field(default=None, max_length=64)
    delivery_channel: Literal["feishu"] | None = None
    delivery: DeliveryInput | None = None
    enabled: bool | None = None
    lookback_days: int | None = Field(default=None, ge=1, le=365)


def _validate(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except ValueError as exc:
        raise AppError(400, 40007, str(exc)) from exc


@router.post("/subscriptions", status_code=201, summary="创建商业订阅")
def create(
    payload: SubscriptionCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    subscription_id = _validate(
        create_subscription,
        user=current_user,
        name=payload.name,
        query=payload.query,
        schedule_type=payload.schedule_type,
        schedule_expr=payload.schedule_expr,
        timezone_name=payload.timezone,
        delivery_channel=payload.delivery_channel,
        delivery_config=payload.delivery.model_dump(),
        enabled=payload.enabled,
        lookback_days=payload.lookback_days,
    )
    return ok(
        request,
        subscription_dict(db.get(Subscription, subscription_id)),
        status_code=201,
    )


@router.get("/subscriptions", summary="当前用户的订阅列表")
def list_subscriptions(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    rows = db.scalars(
        select(Subscription)
        .where(Subscription.user_id == current_user.id)
        .order_by(Subscription.id.desc())
    ).all()
    return ok(
        request,
        {"items": [subscription_dict(row) for row in rows], "total": len(rows)},
    )


@router.get("/subscriptions/{subscription_id}", summary="订阅详情")
def get_subscription(
    subscription_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    row = owned_subscription(db, subscription_id, current_user.id)
    return ok(request, subscription_dict(row))


@router.patch("/subscriptions/{subscription_id}", summary="修改订阅或启停")
def update_subscription(
    subscription_id: int,
    payload: SubscriptionUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    row = owned_subscription(db, subscription_id, current_user.id)
    values = payload.model_dump(exclude_unset=True)
    if "name" in values:
        name = payload.name.strip()
        if not name:
            raise AppError(400, 40007, "订阅名称不能为空")
        row.name = name
    if "query" in values:
        query = " ".join(payload.query.split())
        if len(query) < 2:
            raise AppError(400, 40007, "订阅主题不能为空")
        query_config = dict(row.query_config or {})
        query_config["query"] = query
        row.query_config = query_config
    if "lookback_days" in values:
        query_config = dict(row.query_config or {})
        query_config["lookback_days"] = payload.lookback_days
        row.query_config = query_config
    schedule_type = payload.schedule_type or row.schedule_type
    schedule_expr = payload.schedule_expr or row.schedule_expr
    timezone_name = payload.timezone or row.timezone
    if "delivery_channel" in values and "delivery" not in values:
        raise AppError(400, 40007, "修改投递渠道时必须同时提供 delivery")
    if "delivery" in values:
        channel = payload.delivery_channel or row.delivery_channel
        ciphertext, _ = _validate(
            normalize_delivery, channel, payload.delivery.model_dump()
        )
        row.delivery_channel = channel
        row.delivery_config_ciphertext = ciphertext
    row.schedule_type = schedule_type
    row.schedule_expr = schedule_expr
    row.timezone = timezone_name
    if payload.enabled is not None:
        row.enabled = payload.enabled
    schedule_changed = bool({"schedule_type", "schedule_expr", "timezone"} & values.keys())
    if schedule_changed or "enabled" in values:
        row.next_run_at = (
            _validate(compute_next_run, schedule_type, schedule_expr, timezone_name)
            if row.enabled
            else None
        )
    db.commit()
    db.refresh(row)
    return ok(request, subscription_dict(row))


@router.post("/subscriptions/{subscription_id}/disable", summary="停用订阅")
def disable_subscription(
    subscription_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    row = owned_subscription(db, subscription_id, current_user.id)
    row.enabled = False
    row.next_run_at = None
    db.commit()
    db.refresh(row)
    return ok(request, subscription_dict(row))


@router.delete("/subscriptions/{subscription_id}", summary="删除订阅及其运行、投递记录")
def remove_subscription(
    subscription_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(request, delete_subscription(subscription_id, user_id=current_user.id))


@router.post("/subscriptions/{subscription_id}/run", summary="立即执行订阅")
def run_subscription(
    subscription_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    enforce_api_rate_limit(current_user)
    result = execute_subscription(subscription_id, user_id=current_user.id)
    return ok(request, result)


@router.get("/subscription-runs", summary="当前用户的订阅运行记录")
def list_runs(
    request: Request,
    subscription_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    if subscription_id is not None:
        owned_subscription(db, subscription_id, current_user.id)
    stmt = (
        select(SubscriptionRun)
        .join(Subscription, Subscription.id == SubscriptionRun.subscription_id)
        .where(
            Subscription.user_id == current_user.id,
            SubscriptionRun.trigger_type != TEST_TRIGGER,
        )
    )
    if subscription_id is not None:
        stmt = stmt.where(SubscriptionRun.subscription_id == subscription_id)
    rows = db.scalars(stmt.order_by(SubscriptionRun.id.desc()).limit(limit)).all()
    return ok(request, {"items": [run_dict(db, row) for row in rows], "total": len(rows)})


@router.get("/subscription-runs/{run_id}", summary="订阅运行详情")
def get_run(
    run_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    row = db.scalar(
        select(SubscriptionRun)
        .join(Subscription, Subscription.id == SubscriptionRun.subscription_id)
        .where(
            SubscriptionRun.id == run_id,
            Subscription.user_id == current_user.id,
            SubscriptionRun.trigger_type != TEST_TRIGGER,
        )
    )
    if row is None:
        raise AppError(404, 40409, "订阅运行记录不存在")
    return ok(request, run_dict(db, row))


@router.get("/deliveries", summary="当前用户的投递记录")
def list_deliveries(
    request: Request,
    subscription_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    if subscription_id is not None:
        owned_subscription(db, subscription_id, current_user.id)
    stmt = (
        select(Delivery)
        .join(Subscription, Subscription.id == Delivery.subscription_id)
        .where(Subscription.user_id == current_user.id)
    )
    if subscription_id is not None:
        stmt = stmt.where(Delivery.subscription_id == subscription_id)
    rows = db.scalars(stmt.order_by(Delivery.id.desc()).limit(limit)).all()
    return ok(request, {"items": [delivery_dict(row) for row in rows], "total": len(rows)})


@router.post("/deliveries/{delivery_id}/retry", summary="只重试失败投递")
def retry_delivery(
    delivery_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    result = deliver_delivery(delivery_id, user_id=current_user.id)
    return ok(request, result)
