"""轻量运行时 schema 迁移。

`create_all` 只会创建缺失的表，不会给既有表补列或索引；这里用
`inspect(engine)` 检查后执行幂等 DDL，兼容 SQLite（开发/测试）与 MySQL。
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def _ensure_column(engine: Engine, table: str, column: str, ddl: str) -> None:
    columns = {col["name"] for col in inspect(engine).get_columns(table)}
    if column not in columns:
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))


def _ensure_unique_index(
    engine: Engine, table: str, index: str, columns: str
) -> None:
    indexes = {idx["name"] for idx in inspect(engine).get_indexes(table)}
    if index in indexes:
        return
    if engine.dialect.name == "sqlite":
        ddl = f"CREATE UNIQUE INDEX IF NOT EXISTS {index} ON {table} ({columns})"
    else:
        ddl = f"CREATE UNIQUE INDEX {index} ON {table} ({columns})"
    with engine.begin() as conn:
        conn.execute(text(ddl))


def ensure_runtime_schema(engine: Engine) -> None:
    """补齐并发保护与幂等创建所需的列与唯一索引（幂等）。"""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "subscription_runs" in tables:
        _ensure_column(
            engine,
            "subscription_runs",
            "active_key",
            "active_key VARCHAR(64) NULL",
        )
        _ensure_unique_index(
            engine,
            "subscription_runs",
            "ux_subscription_runs_active_key",
            "active_key",
        )

    if "subscriptions" in tables:
        _ensure_column(
            engine,
            "subscriptions",
            "request_key",
            "request_key VARCHAR(64) NULL",
        )
        _ensure_unique_index(
            engine,
            "subscriptions",
            "ux_subscriptions_user_request_key",
            "user_id, request_key",
        )