"""把 MCP Streamable HTTP 端点挂到现有 FastAPI 进程内。

同一个进程共享 SQLite / Chroma，避免“后端一个进程 + MCP 一个进程”
同时写嵌入式 Chroma 导致 HNSW 索引损坏。MCP 入口只接受 API key。
"""

from __future__ import annotations

import hmac
import json
import logging
import threading
import time
from collections import deque
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


class MCPProxyMiddleware:
    """在 ASGI 层拦截 /mcp；鉴权、限流后交给 FastMCP 的 Starlette app。"""

    def __init__(
        self,
        app: Any,
        mcp_state: dict[str, Any] | None = None,
        path: str = "/mcp",
    ) -> None:
        self.app = app
        # 由 FastAPI lifespan 每个周期重建并写入，不直接持有某个固定 app。
        self.mcp_state = mcp_state if mcp_state is not None else {}
        self.path = path.rstrip("/") or "/"
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        normalized = (scope.get("path") or "").rstrip("/") or "/"
        if normalized != self.path:
            await self.app(scope, receive, send)
            return

        configured = (settings.mcp_api_key or "").strip()
        if not configured:
            await self._send_json(
                send, 503, {"error": "MCP_API_KEY 未配置，MCP 服务暂不可用"}
            )
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        supplied = headers.get("x-api-key", "")
        if not supplied:
            authorization = headers.get("authorization", "")
            if authorization.lower().startswith("bearer "):
                supplied = authorization[7:].strip()

        if not supplied or not hmac.compare_digest(supplied, configured):
            logger.warning("拒绝无效 MCP API key：%s", scope.get("client"))
            await self._send_json(send, 401, {"error": "MCP API key 无效"})
            return

        if not self._allow_request():
            await self._send_json(send, 429, {"error": "MCP 请求过于频繁"})
            return

        forwarded = dict(scope)
        forwarded["path"] = self.path
        forwarded["raw_path"] = self.path.encode("ascii")
        mcp_app = self.mcp_state.get("app")
        if mcp_app is None:
            await self._send_json(send, 503, {"error": "MCP 服务尚未就绪"})
            return
        await mcp_app(forwarded, receive, send)

    def _allow_request(self) -> bool:
        limit = settings.mcp_rate_limit_per_minute
        if limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            while self._hits and now - self._hits[0] >= 60:
                self._hits.popleft()
            if len(self._hits) >= limit:
                return False
            self._hits.append(now)
            return True

    @staticmethod
    async def _send_json(send: Any, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
