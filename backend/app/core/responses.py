"""统一成功响应结构。"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.tracing import get_trace_id


def ok(
    request: Request,
    data: Any = None,
    *,
    status_code: int = 200,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "code": 0,
            "message": "ok",
            "data": data,
            "trace_id": get_trace_id(request),
        },
    )
