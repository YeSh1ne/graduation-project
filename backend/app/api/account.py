"""账户额度与 Token 流水接口（用户端 + 管理员端）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.api.auth import get_current_user
from app.api.skills import require_admin
from app.core.responses import ok
from app.db.models import User
from app.services import token_ledger

router = APIRouter(prefix="/api/v1", tags=["account"])


class RechargeRequest(BaseModel):
    user_id: int = Field(ge=1)
    amount: int = Field(gt=0, le=1_000_000_000)
    idempotency_key: str = Field(min_length=1, max_length=100)
    remark: str = Field(default="管理员模拟充值", max_length=200)

    @field_validator("idempotency_key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        key = value.strip()
        if not key:
            raise ValueError("idempotency_key 不能为空")
        return key


@router.get("/account/balance", summary="查询当前账户余额与冻结额度")
def read_balance(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(request, token_ledger.get_balance(current_user.id))


@router.get("/account/ledger", summary="当前用户 Token 流水（分页）")
def read_ledger(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    biz_type: str | None = Query(default=None, max_length=24),
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(
        request,
        token_ledger.list_ledger(
            current_user.id,
            page=page,
            page_size=page_size,
            biz_type=biz_type,
        ),
    )


@router.post("/admin/recharge", summary="管理员模拟充值入账")
def admin_recharge(
    payload: RechargeRequest,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    result = token_ledger.recharge(
        payload.user_id,
        payload.amount,
        idempotency_key=payload.idempotency_key,
        remark=payload.remark,
        operator_id=admin.id,
    )
    return ok(request, result)


@router.get("/admin/accounts", summary="管理员查看账户余额列表")
def admin_accounts(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, token_ledger.list_accounts(page=page, page_size=page_size))


@router.get("/admin/ledger", summary="管理员按用户查看 Token 流水")
def admin_ledger(
    request: Request,
    user_id: int | None = Query(default=None, ge=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    biz_type: str | None = Query(default=None, max_length=24),
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(
        request,
        token_ledger.list_ledger(
            user_id,
            page=page,
            page_size=page_size,
            biz_type=biz_type,
        ),
    )


@router.get("/admin/accounts/{user_id}/reconcile", summary="管理员对账单用户额度")
def admin_reconcile_account(
    user_id: int,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, token_ledger.reconcile_account(user_id))