"""统一业务异常与参数校验错误响应。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.tracing import get_trace_id


class AppError(Exception):
    """携带 HTTP 状态码与业务错误码的可预期异常。"""

    def __init__(
        self,
        status_code: int,
        code: int,
        message: str,
        data: Any = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.data = data
        self.headers = headers


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(
        request: Request, exc: AppError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "data": exc.data,
                "trace_id": get_trace_id(request),
            },
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # 不回显 input，避免密码等字段出现在错误响应中。
        errors = [
            {
                "loc": list(error.get("loc", [])),
                "msg": error.get("msg", "参数校验失败"),
                "type": error.get("type", "value_error"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content={
                "code": 40001,
                "message": "参数校验失败",
                "data": errors,
                "trace_id": get_trace_id(request),
            },
        )
