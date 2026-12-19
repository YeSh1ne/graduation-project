"""MCP 工具调用审计日志（JSON Lines）。"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.paths import resolve_project_path

_WRITE_LOCK = threading.Lock()


def write_audit(
    tool: str,
    arguments: dict[str, Any],
    outcome: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """记录一次工具调用；日志失败不能影响 MCP 工具本身。"""
    try:
        path: Path = resolve_project_path(settings.mcp_audit_log)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool": tool,
            "arguments": arguments,
            "outcome": outcome,
            "detail": detail or {},
        }
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _WRITE_LOCK, path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:  # noqa: BLE001 - 审计失败不能覆盖业务结果
        pass
