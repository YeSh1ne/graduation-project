"""认证接口：注册、登录和当前用户。"""

from __future__ import annotations

import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.core.responses import ok
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.db.models import User
from app.db.session import get_db
from app.services.token_ledger import ensure_account_in_session

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
bearer_scheme = HTTPBearer(auto_error=False)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        username = value.strip()
        if len(username) < 3:
            raise ValueError("用户名至少 3 个字符")
        if any(char.isspace() for char in username):
            raise ValueError("用户名不能包含空白字符")
        return username

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码 UTF-8 编码不能超过 72 字节")
        return value


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        username = value.strip()
        if not username:
            raise ValueError("用户名不能为空")
        return username


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str


def _auth_error() -> AppError:
    return AppError(401, 40101, "未登录或 Token 无效")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI 依赖：从 Authorization: Bearer <JWT> 解析当前用户。"""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _auth_error()

    try:
        claims = decode_access_token(credentials.credentials)
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise _auth_error() from None

    user = db.get(User, user_id)
    if user is None or user.status != "ACTIVE":
        raise _auth_error()
    return user


@router.post("/register", status_code=201, summary="注册用户")
def register_user(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    existing = db.scalar(select(User.id).where(User.username == payload.username))
    if existing is not None:
        raise AppError(409, 40901, "用户名已存在")

    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role="USER",
        status="ACTIVE",
    )
    db.add(user)
    try:
        db.flush()
        # 新用户在同一事务内创建 Token 账户并写入初始赠送流水。
        ensure_account_in_session(db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, 40901, "用户名已存在") from None

    db.refresh(user)
    return ok(
        request,
        UserOut.model_validate(user).model_dump(),
        status_code=201,
    )


@router.post("/login", summary="登录并获取 JWT")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    user = db.scalar(select(User).where(User.username == payload.username))
    if (
        user is None
        or user.status != "ACTIVE"
        or not verify_password(payload.password, user.password_hash)
    ):
        raise AppError(401, 40101, "用户名或密码错误")

    token = create_access_token(user.id, user.username, user.role)
    return ok(
        request,
        {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": settings.jwt_expire_minutes * 60,
            "user": UserOut.model_validate(user).model_dump(),
        },
    )


@router.get("/me", summary="当前用户信息")
def read_me(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> JSONResponse:
    return ok(request, UserOut.model_validate(current_user).model_dump())
