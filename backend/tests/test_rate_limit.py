"""API 级限流（42901 + Retry-After）单元与接口测试。"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.errors import AppError
from app.core.rate_limit import enforce_api_rate_limit, reset_api_rate_limits
from app.db.models import User
from app.main import app

PASSWORD = "test-password-123"


@pytest.fixture(autouse=True)
def _clean_limiter():
    reset_api_rate_limits()
    yield
    reset_api_rate_limits()


def test_sliding_window_limiter_raises_42901_with_retry_after(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_rate_limit_enabled", True)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr(settings, "api_rate_limit_window_seconds", 60)
    user = User(id=987654, username="rate-user", password_hash="", role="USER", status="ACTIVE")

    enforce_api_rate_limit(user)
    enforce_api_rate_limit(user)
    with pytest.raises(AppError) as exc_info:
        enforce_api_rate_limit(user)
    exc = exc_info.value
    assert exc.status_code == 429
    assert exc.code == 42901
    assert "Retry-After" in (exc.headers or {})
    assert int(exc.headers["Retry-After"]) >= 1
    assert exc.data["bucket"] == "llm"
    assert exc.data["limit"] == 2


def test_rate_limit_disabled_bypasses(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_rate_limit_enabled", False)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 1)
    user = User(id=987653, username="rate-off", password_hash="", role="USER", status="ACTIVE")
    for _ in range(5):
        assert enforce_api_rate_limit(user).allowed is True


def test_agent_api_returns_429_and_retry_after(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_rate_limit_enabled", True)
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 1)
    monkeypatch.setattr(settings, "api_rate_limit_window_seconds", 60)
    with TestClient(app) as client:
        username = f"rate_{uuid.uuid4().hex[:10]}"
        assert client.post(
            "/api/v1/auth/register",
            json={"username": username, "password": PASSWORD},
        ).status_code == 201
        login = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": PASSWORD},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

        first = client.post(
            "/api/v1/agent/run",
            headers=headers,
            json={"message": "对比一下竞品"},
        )
        assert first.status_code == 200, first.text
        assert first.json()["code"] == 0

        second = client.post(
            "/api/v1/agent/run",
            headers=headers,
            json={"message": "对比一下竞品"},
        )
        assert second.status_code == 429
        assert second.json()["code"] == 42901
        assert int(second.headers["Retry-After"]) >= 1
        assert second.json()["data"]["limit"] == 1