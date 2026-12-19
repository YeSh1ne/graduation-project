from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.mcp_server.middleware import MCPProxyMiddleware


class _DummyMCP:
    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, scope, receive, send) -> None:
        self.calls += 1
        body = json.dumps({"path": scope["path"]}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _build_client(
    monkeypatch,
    *,
    api_key: str = "test-secret",
    rate_limit: int = 60,
) -> tuple[TestClient, _DummyMCP]:
    monkeypatch.setattr(settings, "mcp_api_key", api_key)
    monkeypatch.setattr(settings, "mcp_rate_limit_per_minute", rate_limit)
    dummy = _DummyMCP()
    app = FastAPI()
    app.add_middleware(
        MCPProxyMiddleware,
        mcp_state={"app": dummy},
        path="/mcp",
    )
    return TestClient(app), dummy


def test_mcp_middleware_rejects_missing_and_invalid_api_key(monkeypatch) -> None:
    client, dummy = _build_client(monkeypatch)

    missing = client.post("/mcp", json={})
    assert missing.status_code == 401
    assert missing.json()["error"] == "MCP API key 无效"

    wrong = client.post("/mcp", json={}, headers={"X-API-Key": "wrong"})
    assert wrong.status_code == 401

    assert dummy.calls == 0


def test_mcp_middleware_forwards_with_valid_api_key(monkeypatch) -> None:
    client, dummy = _build_client(monkeypatch)

    response = client.post("/mcp", json={}, headers={"X-API-Key": "test-secret"})
    assert response.status_code == 200
    assert response.json() == {"path": "/mcp"}
    assert dummy.calls == 1

    bearer = client.post(
        "/mcp",
        json={},
        headers={"Authorization": "Bearer test-secret"},
    )
    assert bearer.status_code == 200
    assert dummy.calls == 2


def test_mcp_middleware_rejects_when_api_key_not_configured(monkeypatch) -> None:
    client, dummy = _build_client(monkeypatch, api_key="")

    response = client.post("/mcp", json={})
    assert response.status_code == 503
    assert dummy.calls == 0


def test_mcp_middleware_rate_limits_requests(monkeypatch) -> None:
    client, dummy = _build_client(monkeypatch, rate_limit=2)
    headers = {"X-API-Key": "test-secret"}

    assert client.post("/mcp", json={}, headers=headers).status_code == 200
    assert client.post("/mcp", json={}, headers=headers).status_code == 200
    limited = client.post("/mcp", json={}, headers=headers)

    assert limited.status_code == 429
    assert dummy.calls == 2
