"""模型配置与差异化计价：按 provider + model 维护输入/输出 Token 倍率。

未配置、已停用或查表失败时回退到 1:1 默认倍率，保证历史账本口径不变。
倍率使用 Decimal 计算并向上取整；预扣按上下文窗口 * 输入倍率 + 最大输出 * 输出倍率。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.errors import AppError
from app.db import SessionLocal
from app.db.models import ModelConfig

DEFAULT_PROVIDER = "ollama"
DEFAULT_MULTIPLIER = Decimal("1.0000")
MULTIPLIER_QUANT = Decimal("0.0001")
MAX_MULTIPLIER = Decimal("1000")
VALID_PROVIDERS = {"ollama", "external"}


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _format_multiplier(value: Any) -> str:
    decimal = Decimal(str(value if value is not None else DEFAULT_MULTIPLIER))
    return format(decimal.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), "f")


def normalize_provider(provider: str | None) -> str:
    value = str(provider or "").strip().lower()
    if value in {"external", "openai", "openai_compatible", "openai-compatible"}:
        return "external"
    if value == "ollama":
        return "ollama"
    raise AppError(400, 40001, "provider 仅支持 ollama 或 external")


def normalize_model_name(model_name: str | None) -> str:
    value = str(model_name or "").strip()
    if not value:
        raise AppError(400, 40001, "model_name 不能为空")
    if len(value) > 128:
        raise AppError(400, 40001, "model_name 长度不能超过 128")
    return value


def normalize_multiplier(value: Any, field_name: str) -> Decimal:
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise AppError(400, 40001, f"{field_name} 必须是数字") from None
    if not decimal.is_finite() or decimal < 0 or decimal > MAX_MULTIPLIER:
        raise AppError(400, 40001, f"{field_name} 必须在 0 到 {MAX_MULTIPLIER} 之间")
    return decimal.quantize(MULTIPLIER_QUANT, rounding=ROUND_HALF_UP)


def get_active_model_info() -> dict[str, str]:
    """当前运行环境实际会使用的 provider / model（来自 LLM_PROVIDER 与模型配置）。"""
    try:
        from app.services.llm_gateway import LLMGateway

        gateway = LLMGateway()
        return {"provider": gateway.provider, "model": gateway.model}
    except Exception:
        from app.core.config import settings

        return {"provider": DEFAULT_PROVIDER, "model": settings.ollama_model}


def _resolve_pricing_row(
    provider: str,
    model: str,
) -> ModelConfig | None:
    try:
        with SessionLocal() as db:
            return db.scalar(
                select(ModelConfig).where(
                    ModelConfig.provider == provider,
                    ModelConfig.model_name == model,
                    ModelConfig.enabled.is_(True),
                )
            )
    except SQLAlchemyError:
        # 旧库尚未执行 create_all 时，计费退回默认 1:1，避免影响业务调用。
        return None


def resolve_model_pricing(
    provider: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """解析当前模型的计价倍率；无启用配置时回退默认 1:1。"""
    active = None
    if not provider or not model:
        active = get_active_model_info()
        provider = provider or active["provider"]
        model = model or active["model"]
    provider = str(provider or DEFAULT_PROVIDER).strip().lower()
    if provider in {"openai", "openai_compatible", "openai-compatible"}:
        provider = "external"
    model = str(model or "").strip()
    row = _resolve_pricing_row(provider, model) if model else None
    if row is not None:
        return {
            "provider": provider,
            "model": model,
            "input_multiplier": Decimal(row.input_multiplier),
            "output_multiplier": Decimal(row.output_multiplier),
            "source": "config",
            "config_id": row.id,
            "display_name": row.display_name,
        }
    return {
        "provider": provider,
        "model": model,
        "input_multiplier": DEFAULT_MULTIPLIER,
        "output_multiplier": DEFAULT_MULTIPLIER,
        "source": "default",
        "config_id": None,
        "display_name": "",
    }


def ceil_units(value: Decimal) -> int:
    if value <= 0:
        return 0
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def calculate_token_cost(
    prompt_tokens: int,
    completion_tokens: int,
    *,
    provider: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """按模型倍率计算一次调用的额度消耗与可写入流水的计价说明。"""
    prompt = max(0, int(prompt_tokens or 0))
    completion = max(0, int(completion_tokens or 0))
    pricing = resolve_model_pricing(provider, model)
    input_multiplier = pricing["input_multiplier"]
    output_multiplier = pricing["output_multiplier"]
    raw = Decimal(prompt) * input_multiplier + Decimal(completion) * output_multiplier
    cost = ceil_units(raw)
    input_text = _format_multiplier(input_multiplier)
    output_text = _format_multiplier(output_multiplier)
    return {
        "cost": cost,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "provider": pricing["provider"],
        "model": pricing["model"],
        "input_multiplier": float(input_multiplier),
        "output_multiplier": float(output_multiplier),
        "pricing_source": pricing["source"],
        "summary": (
            f"{pricing['provider']}/{pricing['model']} 计价："
            f"{prompt}×{input_text} + {completion}×{output_text} = {cost}"
        )[:255],
    }


def _model_dict(row: ModelConfig, active: dict[str, str]) -> dict[str, Any]:
    return {
        "id": row.id,
        "provider": row.provider,
        "model_name": row.model_name,
        "display_name": row.display_name,
        "input_multiplier": float(row.input_multiplier),
        "output_multiplier": float(row.output_multiplier),
        "enabled": bool(row.enabled),
        "remark": row.remark,
        "is_active": (
            row.provider == active["provider"] and row.model_name == active["model"]
        ),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


def list_model_configs() -> dict[str, Any]:
    active = get_active_model_info()
    pricing = resolve_model_pricing(active["provider"], active["model"])
    with SessionLocal() as db:
        rows = db.scalars(
            select(ModelConfig).order_by(ModelConfig.provider, ModelConfig.model_name)
        ).all()
        items = [_model_dict(row, active) for row in rows]
    return {
        "items": items,
        "total": len(items),
        "active": {
            "provider": active["provider"],
            "model": active["model"],
            "input_multiplier": float(pricing["input_multiplier"]),
            "output_multiplier": float(pricing["output_multiplier"]),
            "pricing_source": pricing["source"],
            "config_id": pricing["config_id"],
        },
    }


def create_model_config(
    *,
    provider: str,
    model_name: str,
    display_name: str = "",
    input_multiplier: Any,
    output_multiplier: Any,
    enabled: bool = True,
    remark: str = "",
) -> dict[str, Any]:
    provider_value = normalize_provider(provider)
    model_value = normalize_model_name(model_name)
    input_value = normalize_multiplier(input_multiplier, "input_multiplier")
    output_value = normalize_multiplier(output_multiplier, "output_multiplier")
    with SessionLocal() as db:
        existing = db.scalar(
            select(ModelConfig).where(
                ModelConfig.provider == provider_value,
                ModelConfig.model_name == model_value,
            )
        )
        if existing is not None:
            raise AppError(409, 40905, "该提供方下已存在同名模型配置")
        row = ModelConfig(
            provider=provider_value,
            model_name=model_value,
            display_name=str(display_name or "").strip()[:128],
            input_multiplier=input_value,
            output_multiplier=output_value,
            enabled=bool(enabled),
            remark=str(remark or "").strip()[:255],
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AppError(409, 40905, "该提供方下已存在同名模型配置") from None
        db.refresh(row)
        return _model_dict(row, get_active_model_info())


def update_model_config(
    model_id: int,
    *,
    provider: str,
    model_name: str,
    display_name: str = "",
    input_multiplier: Any,
    output_multiplier: Any,
    enabled: bool = True,
    remark: str = "",
) -> dict[str, Any]:
    provider_value = normalize_provider(provider)
    model_value = normalize_model_name(model_name)
    input_value = normalize_multiplier(input_multiplier, "input_multiplier")
    output_value = normalize_multiplier(output_multiplier, "output_multiplier")
    with SessionLocal() as db:
        row = db.get(ModelConfig, model_id)
        if row is None:
            raise AppError(404, 40411, "模型配置不存在")
        duplicate = db.scalar(
            select(ModelConfig).where(
                ModelConfig.provider == provider_value,
                ModelConfig.model_name == model_value,
                ModelConfig.id != model_id,
            )
        )
        if duplicate is not None:
            raise AppError(409, 40905, "该提供方下已存在同名模型配置")
        row.provider = provider_value
        row.model_name = model_value
        row.display_name = str(display_name or "").strip()[:128]
        row.input_multiplier = input_value
        row.output_multiplier = output_value
        row.enabled = bool(enabled)
        row.remark = str(remark or "").strip()[:255]
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise AppError(409, 40905, "该提供方下已存在同名模型配置") from None
        db.refresh(row)
        return _model_dict(row, get_active_model_info())


def delete_model_config(model_id: int) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(ModelConfig, model_id)
        if row is None:
            raise AppError(404, 40411, "模型配置不存在")
        result = _model_dict(row, get_active_model_info())
        db.delete(row)
        db.commit()
        return result