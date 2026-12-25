from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app

PASSWORD = "test-password-123"


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _register_and_login(client: TestClient) -> tuple[str, dict[str, str]]:
    username = f"user_{uuid.uuid4().hex[:12]}"
    register = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert register.status_code == 201, register.text

    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    token = login.json()["data"]["access_token"]
    return username, {"Authorization": f"Bearer {token}"}


def test_register_login_me_and_duplicate(client: TestClient) -> None:
    username, headers = _register_and_login(client)

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    body = me.json()
    assert body["code"] == 0
    assert body["data"]["username"] == username
    assert body["data"]["role"] == "USER"
    assert body["trace_id"]
    assert "password_hash" not in body["data"]

    duplicate = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == 40901

    wrong_password = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "wrong-password"},
    )
    assert wrong_password.status_code == 401
    assert wrong_password.json()["code"] == 40101


def test_auth_required_for_me_and_chat(client: TestClient) -> None:
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 401
    assert me.json()["code"] == 40101

    chat = client.post(
        "/api/v1/chat/stream",
        json={"scene": "BUSINESS_INFO", "message": "测试问题"},
    )
    assert chat.status_code == 401
    assert chat.json()["code"] == 40101


def test_validation_error_uses_envelope_and_hides_password(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": "ab", "password": "short"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == 40001
    assert body["data"]
    assert '"input"' not in response.text
    assert '"short"' not in response.text


def test_session_flow_and_ownership(client: TestClient) -> None:
    _, headers_a = _register_and_login(client)
    _, headers_b = _register_and_login(client)

    created = client.post(
        "/api/v1/sessions",
        headers=headers_a,
        json={"title": "新能源行业资讯", "scene": "BUSINESS_INFO"},
    )
    assert created.status_code == 201, created.text
    conversation = created.json()["data"]
    conversation_id = conversation["id"]
    assert conversation["status"] == "ACTIVE"

    listing = client.get("/api/v1/sessions", headers=headers_a)
    assert listing.status_code == 200
    assert listing.json()["data"]["total"] == 1

    other_listing = client.get("/api/v1/sessions", headers=headers_b)
    assert other_listing.status_code == 200
    assert other_listing.json()["data"]["total"] == 0

    renamed = client.patch(
        f"/api/v1/sessions/{conversation_id}",
        headers=headers_a,
        json={"title": "新能源周报"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["title"] == "新能源周报"

    messages = client.get(
        f"/api/v1/sessions/{conversation_id}/messages", headers=headers_a
    )
    assert messages.status_code == 200
    assert messages.json()["data"]["total"] == 0

    for path in (
        f"/api/v1/sessions/{conversation_id}",
        f"/api/v1/sessions/{conversation_id}/messages",
    ):
        forbidden = client.get(path, headers=headers_b)
        assert forbidden.status_code == 404
        assert forbidden.json()["code"] == 40401

    archived = client.delete(
        f"/api/v1/sessions/{conversation_id}", headers=headers_a
    )
    assert archived.status_code == 200
    assert archived.json()["data"]["status"] == "ARCHIVED"

    active_listing = client.get("/api/v1/sessions", headers=headers_a)
    assert active_listing.json()["data"]["total"] == 0

    all_listing = client.get(
        "/api/v1/sessions",
        headers=headers_a,
        params={"include_archived": "true"},
    )
    assert all_listing.json()["data"]["total"] == 1

    archived_chat = client.post(
        "/api/v1/chat/stream",
        headers=headers_a,
        json={
            "conversation_id": conversation_id,
            "scene": "BUSINESS_INFO",
            "message": "归档会话还能继续聊吗？",
        },
    )
    assert archived_chat.status_code == 409
    assert archived_chat.json()["code"] == 40901

    archived_messages = client.get(
        f"/api/v1/sessions/{conversation_id}/messages", headers=headers_a
    )
    assert archived_messages.status_code == 200

    archived_only = client.get(
        "/api/v1/sessions",
        headers=headers_a,
        params={"status": "ARCHIVED"},
    )
    assert archived_only.status_code == 200
    assert archived_only.json()["data"]["total"] == 1
    assert archived_only.json()["data"]["items"][0]["status"] == "ARCHIVED"

    active_only = client.get(
        "/api/v1/sessions",
        headers=headers_a,
        params={"status": "ACTIVE"},
    )
    assert active_only.json()["data"]["total"] == 0

    other_restore = client.post(
        f"/api/v1/sessions/{conversation_id}/restore", headers=headers_b
    )
    assert other_restore.status_code == 404
    assert other_restore.json()["code"] == 40401

    restored = client.post(
        f"/api/v1/sessions/{conversation_id}/restore", headers=headers_a
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["status"] == "ACTIVE"

    # 重复恢复保持幂等。
    restored_again = client.post(
        f"/api/v1/sessions/{conversation_id}/restore", headers=headers_a
    )
    assert restored_again.status_code == 200
    assert restored_again.json()["data"]["status"] == "ACTIVE"

    assert (
        client.get(
            "/api/v1/sessions", headers=headers_a, params={"status": "ARCHIVED"}
        ).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(
            "/api/v1/sessions", headers=headers_a, params={"status": "ACTIVE"}
        ).json()["data"]["total"]
        == 1
    )
