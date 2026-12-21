from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.db import SessionLocal
from app.db.models import User
from app.main import app
from app.search.base import SearchResult

PASSWORD = "test-password-123"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _user_headers(client: TestClient) -> dict[str, str]:
    username = f"user_{uuid.uuid4().hex[:12]}"
    client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _admin_headers() -> dict[str, str]:
    username = f"admin_{uuid.uuid4().hex[:12]}"
    with SessionLocal() as db:
        user = User(
            username=username,
            password_hash=hash_password(PASSWORD),
            role="ADMIN",
            status="ACTIVE",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_access_token(user.id, user.username, user.role)
    return {"Authorization": f"Bearer {token}"}


def test_user_can_list_and_invoke_enabled_skill(client: TestClient, monkeypatch) -> None:
    headers = _user_headers(client)
    monkeypatch.setattr(
        "app.skills.packages.news_search.scripts.adapter.search_web",
        lambda *args, **kwargs: [
            SearchResult(
                title="REST 离线资讯",
                url="https://example.com/rest-news",
                engine="so360",
                rank=1,
            )
        ],
    )

    listing = client.get("/api/v1/skills", headers=headers)
    assert listing.status_code == 200, listing.text
    assert {item["skill_id"] for item in listing.json()["data"]["items"]} >= {
        "news_search",
        "subscription_search",
        "subscription_manage",
        "notification_push",
    }

    response = client.post(
        "/api/v1/skills/news_search/invoke",
        headers=headers,
        json={"arguments": {"query": "人工智能", "limit": 1}},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "OK"
    assert data["result"]["results"][0]["title"] == "REST 离线资讯"


def test_skill_admin_routes_reject_normal_user(client: TestClient) -> None:
    headers = _user_headers(client)
    response = client.post("/api/v1/skills/subscription_manage/disable", headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == 40301

    versions = client.get("/api/v1/skills/news_search/versions", headers=headers)
    assert versions.status_code == 403


def test_admin_disable_enable_and_read_call_audit(client: TestClient, monkeypatch) -> None:
    user_headers = _user_headers(client)
    admin_headers = _admin_headers()
    monkeypatch.setattr(
        "app.skills.packages.news_search.scripts.adapter.search_web", lambda *args, **kwargs: []
    )
    invoked = client.post(
        "/api/v1/skills/news_search/invoke",
        headers=user_headers,
        json={"arguments": {"query": "人工智能"}},
    )
    assert invoked.status_code == 200

    disabled = client.post(
        "/api/v1/skills/subscription_manage/disable", headers=admin_headers
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["data"]["enabled"] is False
    try:
        rejected = client.post(
            "/api/v1/skills/subscription_manage/invoke",
            headers=user_headers,
            json={"arguments": {"action": "list"}},
        )
        assert rejected.status_code == 409
    finally:
        enabled = client.post(
            "/api/v1/skills/subscription_manage/enable", headers=admin_headers
        )
    assert enabled.status_code == 200
    assert enabled.json()["data"]["enabled"] is True

    calls = client.get("/api/v1/skills/news_search/calls", headers=admin_headers)
    assert calls.status_code == 200, calls.text
    assert calls.json()["data"]["items"][0]["status"] == "OK"
