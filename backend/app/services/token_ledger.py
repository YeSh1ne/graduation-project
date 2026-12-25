"""Token 账本：余额、预扣、按实际用量结算、失败回滚、模拟充值与对账。

当前运行环境为 SQLite/MySQL，使用数据库事务内的条件 UPDATE 保证并发预扣不透支；
Redis Lua 预扣作为后续部署增强，不改变本模块的账本口径：
- 流水 delta 之和始终等于账户可用余额 balance；
- 冻结额 frozen 始终等于所有 HELD 预扣之和；
- 预扣：balance -= amount, frozen += amount；
- 结算：frozen -= amount；实际 <= 预扣时退回差额，实际 > 预扣时从可用余额补扣；
- 回滚：frozen -= amount, balance += amount。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.db import SessionLocal, utcnow
from app.db.models import TokenAccount, TokenHold, TokenLedger, User
from app.services.model_configs import (
    calculate_token_cost,
    ceil_units,
    resolve_model_pricing,
)

INITIAL_GRANT_BIZ_TYPE = "GRANT"
HOLD_BIZ_TYPE = "HOLD"
SETTLE_BIZ_TYPE = "SETTLE"
REFUND_BIZ_TYPE = "REFUND"
RECHARGE_BIZ_TYPE = "RECHARGE"


class InsufficientTokensError(AppError):
    """可用余额不足；统一映射 HTTP 429 / code 42902。"""

    def __init__(self, balance: int, required: int) -> None:
        super().__init__(
            429,
            42902,
            "Token 余额不足",
            {"balance": balance, "required": required},
        )


def llm_call_reserve_tokens(
    provider: str | None = None,
    model: str | None = None,
) -> int:
    """单次 LLM 调用的保守预扣上限：按当前模型倍率加权上下文窗口与最大输出。"""
    pricing = resolve_model_pricing(provider, model)
    raw = (
        Decimal(int(settings.llm_num_ctx)) * pricing["input_multiplier"]
        + Decimal(int(settings.llm_max_tokens)) * pricing["output_multiplier"]
    )
    return max(1, ceil_units(raw))


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _account_dict(account: TokenAccount) -> dict[str, Any]:
    return {
        "user_id": account.user_id,
        "balance": int(account.balance),
        "frozen": int(account.frozen),
        "total": int(account.balance) + int(account.frozen),
        "updated_at": _iso(account.updated_at),
    }


def _hold_dict(hold: TokenHold) -> dict[str, Any]:
    return {
        "id": hold.id,
        "user_id": hold.user_id,
        "amount": int(hold.amount),
        "actual_tokens": hold.actual_tokens,
        "status": hold.status,
        "biz_type": hold.biz_type,
        "biz_id": hold.biz_id,
        "idempotency_key": hold.idempotency_key,
        "created_at": _iso(hold.created_at),
        "settled_at": _iso(hold.settled_at),
    }


def _ledger_dict(row: TokenLedger) -> dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "biz_type": row.biz_type,
        "biz_id": row.biz_id,
        "delta": int(row.delta),
        "balance_after": int(row.balance_after),
        "idempotency_key": row.idempotency_key,
        "remark": row.remark,
        "created_at": _iso(row.created_at),
    }


def ensure_account_in_session(
    db: Session, user_id: int, *, initial_grant: int | None = None
) -> TokenAccount:
    """在调用方事务内确保账户存在；新账户按 initial_grant 写入 GRANT 流水。"""
    account = db.scalar(select(TokenAccount).where(TokenAccount.user_id == user_id))
    if account is not None:
        return account
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, 40408, "用户不存在")
    grant = (
        max(0, int(settings.initial_token_grant))
        if initial_grant is None
        else max(0, int(initial_grant))
    )
    account = TokenAccount(user_id=user_id, balance=grant, frozen=0)
    db.add(account)
    db.flush()
    if grant > 0:
        db.add(
            TokenLedger(
                user_id=user_id,
                biz_type=INITIAL_GRANT_BIZ_TYPE,
                biz_id=f"user:{user_id}",
                delta=grant,
                balance_after=grant,
                idempotency_key=f"grant:{user_id}",
                remark="新用户初始额度",
            )
        )
        db.flush()
    return account


def ensure_account(user_id: int, *, initial_grant: int | None = None) -> TokenAccount:
    """幂等确保账户存在；并发首次创建时由 user_id 唯一约束兜底。"""
    with SessionLocal() as db:
        try:
            account = ensure_account_in_session(
                db, user_id, initial_grant=initial_grant
            )
            db.commit()
            return account
        except IntegrityError:
            db.rollback()
    with SessionLocal() as db:
        account = db.scalar(
            select(TokenAccount).where(TokenAccount.user_id == user_id)
        )
        if account is None:  # pragma: no cover - 唯一冲突后必然可读到既有账户
            raise AppError(500, 50009, "Token 账户初始化失败")
        return account


def get_balance(user_id: int) -> dict[str, Any]:
    with SessionLocal() as db:
        account = ensure_account_in_session(db, user_id)
        db.commit()
        return _account_dict(account)


def reserve_tokens(
    user_id: int,
    amount: int,
    *,
    biz_type: str,
    biz_id: str | None = None,
    idempotency_key: str,
) -> dict[str, Any]:
    """原子预扣：仅当可用余额 >= amount 时成功，否则抛 429/42902。"""
    amount = int(amount)
    if amount <= 0:
        raise AppError(400, 40001, "预扣额度必须大于 0")
    key = str(idempotency_key or "").strip()
    if not key or len(key) > 110:
        raise AppError(400, 40001, "idempotency_key 无效")
    ensure_account(user_id)

    with SessionLocal() as db:
        existing = db.scalar(
            select(TokenHold).where(TokenHold.idempotency_key == key)
        )
        if existing is not None:
            if existing.user_id != user_id or int(existing.amount) != amount:
                raise AppError(409, 40902, "idempotency_key 已被其他预扣使用")
            return _hold_dict(existing)

        result = db.execute(
            update(TokenAccount)
            .where(
                TokenAccount.user_id == user_id,
                TokenAccount.balance >= amount,
            )
            .values(
                balance=TokenAccount.balance - amount,
                frozen=TokenAccount.frozen + amount,
                updated_at=utcnow(),
            )
        )
        if result.rowcount != 1:
            db.rollback()
            with SessionLocal() as read_db:
                account = read_db.scalar(
                    select(TokenAccount).where(TokenAccount.user_id == user_id)
                )
                balance = int(account.balance) if account is not None else 0
            raise InsufficientTokensError(balance=balance, required=amount)

        account = db.scalar(
            select(TokenAccount).where(TokenAccount.user_id == user_id)
        )
        assert account is not None
        hold = TokenHold(
            user_id=user_id,
            amount=amount,
            status="HELD",
            biz_type=biz_type,
            biz_id=biz_id,
            idempotency_key=key,
        )
        db.add(hold)
        db.flush()
        db.add(
            TokenLedger(
                user_id=user_id,
                biz_type=HOLD_BIZ_TYPE,
                biz_id=biz_id or f"hold:{hold.id}",
                delta=-amount,
                balance_after=int(account.balance),
                idempotency_key=f"hold:{key}",
                remark=f"{biz_type} 预扣",
            )
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(
                select(TokenHold).where(TokenHold.idempotency_key == key)
            )
            if existing is not None and existing.user_id == user_id and int(existing.amount) == amount:
                return _hold_dict(existing)
            raise AppError(409, 40902, "idempotency_key 已被其他预扣使用") from None
        db.refresh(hold)
        return _hold_dict(hold)


def settle_hold(
    hold_id: int, actual_tokens: int, *, note: str | None = None
) -> dict[str, Any]:
    """按实际额度消耗结算：多退少补；已终态的预扣重复调用保持幂等。

    ``actual_tokens`` 是经模型倍率折算后的实际扣减额度；``note`` 用于把计价明细写入流水备注。
    """
    actual_tokens = max(0, int(actual_tokens))
    note_text = str(note or "").strip()[:180]
    with SessionLocal() as db:
        hold = db.scalar(
            select(TokenHold).where(TokenHold.id == hold_id).with_for_update()
        )
        if hold is None:
            raise AppError(404, 40410, "预扣记录不存在")
        if hold.status != "HELD":
            return _hold_dict(hold)

        account = db.scalar(
            select(TokenAccount)
            .where(TokenAccount.user_id == hold.user_id)
            .with_for_update()
        )
        if account is None:  # pragma: no cover - 预扣时已确保账户存在
            raise AppError(500, 50009, "Token 账户不存在")

        amount = int(hold.amount)
        actual = actual_tokens
        if actual <= amount:
            refund = amount - actual
            account.frozen = int(account.frozen) - amount
            account.balance = int(account.balance) + refund
            delta = refund
            remark = f"结算实际消耗 {actual}，退回 {refund}"
        else:
            extra = actual - amount
            if int(account.balance) < extra:
                # 预扣已按上下文窗口 + 最大输出保守取值；极端情况下只扣可用余额，避免余额为负。
                extra = int(account.balance)
                actual = amount + extra
                remark = f"结算实际消耗超过预扣，按可用余额补扣 {extra}"
            else:
                remark = f"结算实际消耗 {actual}，补扣 {extra}"
            account.frozen = int(account.frozen) - amount
            account.balance = int(account.balance) - extra
            delta = -extra
        if note_text:
            remark = f"{remark}（{note_text}）"[:255]
        account.updated_at = utcnow()
        hold.status = "SETTLED"
        hold.actual_tokens = actual
        hold.settled_at = utcnow()
        db.add(
            TokenLedger(
                user_id=hold.user_id,
                biz_type=SETTLE_BIZ_TYPE,
                biz_id=hold.biz_id or f"hold:{hold.id}",
                delta=delta,
                balance_after=int(account.balance),
                idempotency_key=f"settle:{hold.id}",
                remark=remark,
            )
        )
        db.commit()
        db.refresh(hold)
        return _hold_dict(hold)


def release_hold(hold_id: int) -> dict[str, Any]:
    """整笔回滚预扣；已终态的预扣重复调用保持幂等。"""
    with SessionLocal() as db:
        hold = db.scalar(
            select(TokenHold).where(TokenHold.id == hold_id).with_for_update()
        )
        if hold is None:
            raise AppError(404, 40410, "预扣记录不存在")
        if hold.status != "HELD":
            return _hold_dict(hold)

        account = db.scalar(
            select(TokenAccount)
            .where(TokenAccount.user_id == hold.user_id)
            .with_for_update()
        )
        if account is None:  # pragma: no cover
            raise AppError(500, 50009, "Token 账户不存在")
        amount = int(hold.amount)
        account.frozen = int(account.frozen) - amount
        account.balance = int(account.balance) + amount
        account.updated_at = utcnow()
        hold.status = "REFUNDED"
        hold.settled_at = utcnow()
        db.add(
            TokenLedger(
                user_id=hold.user_id,
                biz_type=REFUND_BIZ_TYPE,
                biz_id=hold.biz_id or f"hold:{hold.id}",
                delta=amount,
                balance_after=int(account.balance),
                idempotency_key=f"refund:{hold.id}",
                remark="模型调用失败或取消，回滚预扣",
            )
        )
        db.commit()
        db.refresh(hold)
        return _hold_dict(hold)


def recharge(
    user_id: int,
    amount: int,
    *,
    idempotency_key: str,
    remark: str = "",
    operator_id: int | None = None,
) -> dict[str, Any]:
    """管理员模拟充值；同一 idempotency_key 重复提交返回同一结果。"""
    amount = int(amount)
    if amount <= 0:
        raise AppError(400, 40001, "充值额度必须大于 0")
    key = str(idempotency_key or "").strip()
    if not key or len(key) > 100:
        raise AppError(400, 40001, "idempotency_key 无效")
    ledger_key = f"recharge:{key}"
    ensure_account(user_id)

    with SessionLocal() as db:
        existing = db.scalar(
            select(TokenLedger).where(TokenLedger.idempotency_key == ledger_key)
        )
        if existing is not None:
            if (
                existing.user_id != user_id
                or existing.biz_type != RECHARGE_BIZ_TYPE
                or int(existing.delta) != amount
            ):
                raise AppError(409, 40902, "idempotency_key 已被其他充值请求使用")
            account = db.scalar(
                select(TokenAccount).where(TokenAccount.user_id == user_id)
            )
            assert account is not None
            return {
                "account": _account_dict(account),
                "ledger": _ledger_dict(existing),
                "idempotent": True,
            }

        result = db.execute(
            update(TokenAccount)
            .where(TokenAccount.user_id == user_id)
            .values(
                balance=TokenAccount.balance + amount,
                updated_at=utcnow(),
            )
        )
        if result.rowcount != 1:
            db.rollback()
            raise AppError(404, 40408, "用户不存在")
        account = db.scalar(
            select(TokenAccount).where(TokenAccount.user_id == user_id)
        )
        assert account is not None
        entry = TokenLedger(
            user_id=user_id,
            biz_type=RECHARGE_BIZ_TYPE,
            biz_id=f"admin:{operator_id}" if operator_id is not None else None,
            delta=amount,
            balance_after=int(account.balance),
            idempotency_key=ledger_key,
            remark=(remark or "管理员模拟充值").strip()[:255],
        )
        db.add(entry)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(
                select(TokenLedger).where(TokenLedger.idempotency_key == ledger_key)
            )
            if (
                existing is not None
                and existing.user_id == user_id
                and int(existing.delta) == amount
            ):
                with SessionLocal() as read_db:
                    account = read_db.scalar(
                        select(TokenAccount).where(TokenAccount.user_id == user_id)
                    )
                    assert account is not None
                    return {
                        "account": _account_dict(account),
                        "ledger": _ledger_dict(existing),
                        "idempotent": True,
                    }
            raise AppError(409, 40902, "idempotency_key 已被其他充值请求使用") from None
        db.refresh(account)
        db.refresh(entry)
        return {
            "account": _account_dict(account),
            "ledger": _ledger_dict(entry),
            "idempotent": False,
        }


def list_ledger(
    user_id: int | None = None,
    *,
    page: int = 1,
    page_size: int = 20,
    biz_type: str | None = None,
) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(1, min(100, int(page_size)))
    conditions = []
    if user_id is not None:
        conditions.append(TokenLedger.user_id == user_id)
    if biz_type:
        conditions.append(TokenLedger.biz_type == biz_type.upper())
    with SessionLocal() as db:
        total = int(
            db.scalar(
                select(func.count(TokenLedger.id)).where(*conditions)
            )
            or 0
        )
        rows = db.scalars(
            select(TokenLedger)
            .where(*conditions)
            .order_by(TokenLedger.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return {
            "items": [_ledger_dict(row) for row in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


def list_accounts(*, page: int = 1, page_size: int = 20) -> dict[str, Any]:
    page = max(1, int(page))
    page_size = max(1, min(100, int(page_size)))
    with SessionLocal() as db:
        # 管理员也可能有账户；这里只列出已创建账户的用户，并按用户 id 排序。
        total = int(db.scalar(select(func.count(TokenAccount.id))) or 0)
        rows = db.execute(
            select(TokenAccount, User)
            .join(User, User.id == TokenAccount.user_id)
            .order_by(TokenAccount.user_id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        items = []
        for account, user in rows:
            item = _account_dict(account)
            item.update({"username": user.username, "role": user.role})
            items.append(item)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        }


def reconcile_account(user_id: int) -> dict[str, Any]:
    """对账：流水累计 == 可用余额；活动预扣合计 == 冻结额度；两者均不为负。"""
    with SessionLocal() as db:
        account = ensure_account_in_session(db, user_id)
        db.commit()
        ledger_sum = int(
            db.scalar(
                select(func.coalesce(func.sum(TokenLedger.delta), 0)).where(
                    TokenLedger.user_id == user_id
                )
            )
            or 0
        )
        active_hold_sum = int(
            db.scalar(
                select(func.coalesce(func.sum(TokenHold.amount), 0)).where(
                    TokenHold.user_id == user_id, TokenHold.status == "HELD"
                )
            )
            or 0
        )
        issues: list[str] = []
        if ledger_sum != int(account.balance):
            issues.append("流水累计与可用余额不一致")
        if int(account.balance) < 0:
            issues.append("可用余额为负")
        if int(account.frozen) < 0:
            issues.append("冻结额度为负")
        if active_hold_sum != int(account.frozen):
            issues.append("活动预扣合计与冻结额度不一致")
        return {
            "user_id": user_id,
            "ok": not issues,
            "balance": int(account.balance),
            "frozen": int(account.frozen),
            "ledger_sum": ledger_sum,
            "active_hold_sum": active_hold_sum,
            "issues": issues,
        }