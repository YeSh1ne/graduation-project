"""请求 trace_id ASGI 中间件。

使用纯 ASGI 实现，避免 BaseHTTPMiddleware 影响 SSE 流式响应。
"""

from __future__ import annotations

import secrets

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class TraceIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        trace_id = secrets.token_hex(8)
        scope.setdefault("state", {})["trace_id"] = trace_id

        async def send_with_trace(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Trace-Id"] = trace_id
            await send(message)

        await self.app(scope, receive, send_with_trace)


def get_trace_id(request: object) -> str:
    """从 Request.state 读取 trace_id；缺失时补一个，供单元测试直接调用。"""
    state = getattr(request, "state", None)
    trace_id = getattr(state, "trace_id", None)
    return trace_id or secrets.token_hex(8)
