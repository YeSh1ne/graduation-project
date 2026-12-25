from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.security import create_access_token, hash_password
from app.db import SessionLocal, init_db
from app.db.models import User, Workflow, WorkflowRun, WorkflowVersion
from app.main import app
from app.skills.registry import register_configured_skills
from app.workflows.registry import register_configured_workflows, register_definition

PASSWORD = "test-password-123"


@pytest.fixture(autouse=True)
def cleanup_admin_workflows() -> Iterator[None]:
    yield
    with SessionLocal() as db:
        ids = db.scalars(
            select(Workflow.id).where(Workflow.workflow_id.like("admin_%"))
        ).all()
        if ids:
            db.execute(delete(WorkflowRun).where(WorkflowRun.workflow_id.in_(ids)))
            db.execute(
                delete(WorkflowVersion).where(WorkflowVersion.workflow_id.in_(ids))
            )
            db.execute(delete(Workflow).where(Workflow.id.in_(ids)))
            db.commit()


def _client() -> TestClient:
    init_db()
    register_configured_skills()
    register_configured_workflows()
    return TestClient(app)


def _user_headers(client: TestClient) -> dict[str, str]:
    username = f"wf_user_{uuid.uuid4().hex[:12]}"
    client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _admin() -> tuple[User, dict[str, str]]:
    username = f"wf_admin_{uuid.uuid4().hex[:12]}"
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
    return user, {"Authorization": f"Bearer {token}"}


def _definition(workflow_id: str, version: str, name: str) -> dict:
    return {
        "workflow_id": workflow_id,
        "name": name,
        "version": version,
        "description": f"{name} {version}",
        "enabled": True,
        "nodes": [
            {"id": "start", "type": "start", "next": "end"},
            {"id": "end", "type": "end", "answer": f"answer {version}"},
        ],
    }


def test_admin_workflow_routes_require_admin() -> None:
    with _client() as client:
        headers = _user_headers(client)
        for method, path in [
            ("get", "/api/v1/admin/workflows"),
            ("get", "/api/v1/admin/workflows/business_news"),
            ("post", "/api/v1/admin/workflows/business_news/disable"),
            ("get", "/api/v1/admin/workflows/business_news/runs"),
        ]:
            response = getattr(client, method)(path, headers=headers)
            assert response.status_code == 403, (path, response.text)
            assert response.json()["code"] == 40301


def test_admin_lists_workflows_and_versions_with_detail() -> None:
    with _client() as client:
        _, admin_headers = _admin()
        listing = client.get("/api/v1/admin/workflows", headers=admin_headers)
        assert listing.status_code == 200, listing.text
        data = listing.json()["data"]
        assert data["total"] == len(data["items"])
        by_id = {item["workflow_id"]: item for item in data["items"]}
        assert {"business_news", "subscription_digest"} <= set(by_id)
        business = by_id["business_news"]
        assert business["enabled"] is True
        assert business["version_count"] >= 1
        assert business["node_count"] >= 2
        assert "last_run" in business

        detail = client.get(
            "/api/v1/admin/workflows/business_news", headers=admin_headers
        )
        assert detail.status_code == 200, detail.text
        body = detail.json()["data"]
        assert body["workflow_id"] == "business_news"
        assert body["current_version"] == business["current_version"]
        assert body["nodes"] == body["definition"]["nodes"]
        assert len(body["versions"]) == business["version_count"]
        current_versions = [v for v in body["versions"] if v["current"]]
        assert len(current_versions) == 1
        assert current_versions[0]["version"] == body["current_version"]
        assert current_versions[0]["status"] == "ACTIVE"
        assert current_versions[0]["definition"]["workflow_id"] == "business_news"


def test_admin_disable_enable_and_version_rollback_persists() -> None:
    workflow_id = f"admin_wf_{uuid.uuid4().hex[:8]}"
    with _client() as client:
        _, admin_headers = _admin()
        user_headers = _user_headers(client)

        created = client.post(
            "/api/v1/workflows",
            headers=admin_headers,
            json=_definition(workflow_id, "1.0.0", "旧版本"),
        )
        assert created.status_code == 201, created.text
        upgraded = client.post(
            "/api/v1/workflows",
            headers=admin_headers,
            json=_definition(workflow_id, "1.1.0", "新版本"),
        )
        assert upgraded.status_code == 201, upgraded.text

        detail = client.get(
            f"/api/v1/admin/workflows/{workflow_id}", headers=admin_headers
        )
        assert detail.status_code == 200
        assert detail.json()["data"]["current_version"] == "1.1.0"
        assert len(detail.json()["data"]["versions"]) == 2

        rolled_back = client.post(
            f"/api/v1/admin/workflows/{workflow_id}/versions/1.0.0/activate",
            headers=admin_headers,
        )
        assert rolled_back.status_code == 200, rolled_back.text
        body = rolled_back.json()["data"]
        assert body["current_version"] == "1.0.0"
        assert body["name"] == "旧版本"
        statuses = {v["version"]: v["status"] for v in body["versions"]}
        assert statuses == {"1.0.0": "ACTIVE", "1.1.0": "DEPRECATED"}

        # 模拟重启同步：磁盘仍是 1.1.0 但已登记过，应保留管理员回滚后的 1.0.0。
        register_definition(_definition(workflow_id, "1.1.0", "新版本"), preserve_state=True)
        kept = client.get(
            f"/api/v1/admin/workflows/{workflow_id}", headers=admin_headers
        )
        assert kept.json()["data"]["current_version"] == "1.0.0"

        # 新版本首次登记则自动切到新版本。
        register_definition(_definition(workflow_id, "1.2.0", "更新版本"), preserve_state=True)
        advanced = client.get(
            f"/api/v1/admin/workflows/{workflow_id}", headers=admin_headers
        )
        assert advanced.json()["data"]["current_version"] == "1.2.0"

        missing_version = client.post(
            f"/api/v1/admin/workflows/{workflow_id}/versions/9.9.9/activate",
            headers=admin_headers,
        )
        assert missing_version.status_code == 404
        assert missing_version.json()["code"] == 40406

        disabled = client.post(
            f"/api/v1/admin/workflows/{workflow_id}/disable", headers=admin_headers
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["data"]["enabled"] is False
        current = [
            v for v in disabled.json()["data"]["versions"] if v["current"]
        ][0]
        assert current["status"] == "DISABLED"
        assert workflow_id not in {
            item["workflow_id"]
            for item in client.get("/api/v1/workflows", headers=user_headers).json()["data"]["items"]
        }
        run_disabled = client.post(
            f"/api/v1/workflows/{workflow_id}/run",
            headers=user_headers,
            json={"message": "测试停用"},
        )
        assert run_disabled.status_code == 404
        assert workflow_id in {
            item["workflow_id"]
            for item in client.get(
                "/api/v1/admin/workflows", headers=admin_headers
            ).json()["data"]["items"]
        }

        enabled = client.post(
            f"/api/v1/admin/workflows/{workflow_id}/enable", headers=admin_headers
        )
        assert enabled.status_code == 200, enabled.text
        assert enabled.json()["data"]["enabled"] is True
        assert enabled.json()["data"]["versions"][0]["status"] == "ACTIVE"
        assert workflow_id in {
            item["workflow_id"]
            for item in client.get("/api/v1/workflows", headers=user_headers).json()["data"]["items"]
        }

        for path in [
            "/api/v1/admin/workflows/missing_workflow",
            "/api/v1/admin/workflows/missing_workflow/runs",
        ]:
            missing = client.get(path, headers=admin_headers)
            assert missing.status_code == 404, (path, missing.text)
            assert missing.json()["code"] == 40406


def test_admin_workflow_runs_are_global_filterable_and_readable() -> None:
    workflow_id = f"admin_runs_{uuid.uuid4().hex[:8]}"
    with _client() as client:
        _, admin_headers = _admin()
        register_definition(_definition(workflow_id, "1.0.0", "运行记录测试"))
        user_headers = _user_headers(client)
        user_id = client.get(
            "/api/v1/account/balance", headers=user_headers
        ).json()["data"]["user_id"]
        with SessionLocal() as db:
            user = db.get(User, user_id)
            workflow = db.scalar(select(Workflow).where(Workflow.workflow_id == workflow_id))
            assert workflow is not None
            started = datetime(2026, 12, 25, 9, 0, 0)
            succeed = WorkflowRun(
                workflow_id=workflow.id,
                workflow_version="1.0.0",
                user_id=user.id,
                status="SUCCEEDED",
                state={"workflow_id": workflow_id, "answer": "成功答案内容"},
                started_at=started,
                finished_at=started + timedelta(seconds=2),
            )
            failed = WorkflowRun(
                workflow_id=workflow.id,
                workflow_version="1.0.0",
                user_id=user.id,
                status="FAILED",
                state={"workflow_id": workflow_id, "error": "模拟执行失败"},
                started_at=started,
                finished_at=started + timedelta(seconds=1),
            )
            db.add_all([succeed, failed])
            db.commit()
            db.refresh(succeed)
            db.refresh(failed)
            succeed_id, failed_id = succeed.id, failed.id
            username = user.username

        listing = client.get(
            f"/api/v1/admin/workflows/{workflow_id}/runs",
            headers=admin_headers,
        )
        assert listing.status_code == 200, listing.text
        data = listing.json()["data"]
        assert data["total"] == 2
        assert [item["run_id"] for item in data["items"]] == [failed_id, succeed_id]
        assert data["items"][0]["username"] == username
        assert data["items"][0]["error"] == "模拟执行失败"
        assert data["items"][1]["answer_preview"] == "成功答案内容"
        assert data["items"][1]["duration_ms"] == 2000

        filtered = client.get(
            f"/api/v1/admin/workflows/{workflow_id}/runs?status=FAILED&limit=1&offset=0",
            headers=admin_headers,
        )
        assert filtered.status_code == 200, filtered.text
        filtered_data = filtered.json()["data"]
        assert filtered_data["total"] == 1
        assert filtered_data["items"][0]["run_id"] == failed_id

        detail = client.get(
            f"/api/v1/workflow-runs/{succeed_id}", headers=admin_headers
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["state"]["answer"] == "成功答案内容"

        summary = client.get(
            "/api/v1/admin/workflows", headers=admin_headers
        ).json()["data"]["items"]
        target = next(item for item in summary if item["workflow_id"] == workflow_id)
        assert target["run_count"] == 2
        assert target["last_run"]["run_id"] == failed_id
        assert target["last_run"]["username"] == username