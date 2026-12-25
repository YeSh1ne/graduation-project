"""账户额度与 Token 流水接口（用户端 + 管理员端）。"""

from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.api.auth import get_current_user
from app.api.skills import require_admin
from app.core.responses import ok
from app.db.models import User
from app.services import model_configs, token_ledger

router = APIRouter(prefix="/api/v1", tags=["account"])


class ModelConfigRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=16)
    model_name: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    input_multiplier: Decimal = Field(ge=0, le=1000)
    output_multiplier: Decimal = Field(ge=0, le=1000)
    enabled: bool = True
    remark: str = Field(default="", max_length=255)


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


@router.get("/admin/models", summary="管理员查看模型计费配置与当前生效模型")
def admin_list_models(
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, model_configs.list_model_configs())


@router.post("/admin/models", summary="管理员新增模型计费配置")
def admin_create_model(
    payload: ModelConfigRequest,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(
        request,
        model_configs.create_model_config(
            provider=payload.provider,
            model_name=payload.model_name,
            display_name=payload.display_name,
            input_multiplier=payload.input_multiplier,
            output_multiplier=payload.output_multiplier,
            enabled=payload.enabled,
            remark=payload.remark,
        ),
    )


@router.put("/admin/models/{model_id}", summary="管理员更新模型计费配置")
def admin_update_model(
    model_id: int,
    payload: ModelConfigRequest,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(
        request,
        model_configs.update_model_config(
            model_id,
            provider=payload.provider,
            model_name=payload.model_name,
            display_name=payload.display_name,
            input_multiplier=payload.input_multiplier,
            output_multiplier=payload.output_multiplier,
            enabled=payload.enabled,
            remark=payload.remark,
        ),
    )


@router.delete("/admin/models/{model_id}", summary="管理员删除模型计费配置")
def admin_delete_model(
    model_id: int,
    request: Request,
    admin: User = Depends(require_admin),
) -> JSONResponse:
    return ok(request, model_configs.delete_model_config(model_id))