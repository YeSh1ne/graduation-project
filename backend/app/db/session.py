"""数据库引擎、会话工厂与初始化。"""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.paths import resolve_sqlite_url
from app.db.base import Base

DATABASE_URL = resolve_sqlite_url(settings.database_url)

if DATABASE_URL.startswith("sqlite:///"):
    sqlite_file = DATABASE_URL[len("sqlite:///") :]
    if sqlite_file not in {"", ":memory:"}:
        Path(sqlite_file).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    DATABASE_URL,
    connect_args=(
        {"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
    ),
    pool_pre_ping=True,
    future=True,
)
SessionLocal = sessionmaker(
    bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """创建缺失的表并补齐运行时列/索引（幂等）。"""
    from app.db import models  # noqa: F401  # 注册所有模型
    from app.db.migrations import ensure_runtime_schema

    Base.metadata.create_all(bind=engine)
    ensure_runtime_schema(engine)
