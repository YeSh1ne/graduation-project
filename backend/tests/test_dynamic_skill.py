from __future__ import annotations

import asyncio
import io
import json
import uuid
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agent.runtime import run_agent
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.db import SessionLocal, init_db
from app.db.models import Skill, SkillRolePolicy, ToolCall, User
from app.main import app
from app.mcp_server.server import create_mcp_server, skill_list
from app.services.llm_gateway import LLMCompletion, LLMGateway
from app.skills.base import SkillContext
from app.skills.lifecycle import (
    install_skill_package,
    list_installed_packages,
    uninstall_skill_package,
)
from app.skills.registry import (
    DEFAULT_ROLE_PERMISSIONS,
    get_role_permissions,
    get_skill,
    invoke_skill,
    list_role_permissions,
    register_configured_skills,
    set_role_permissions,
)

PACKAGES = Path(__file__).resolve().parents[1] / "app" / "skills" / "packages"
PASSWORD = "test-password-123"


def _build_package(
    skill_id: str,
    *,
    version: str = "1.0.0",
    permission: str = "echo:run",
    result_version: str = "v1",
    top_level_dir: bool = False,
    extra_files: dict[str, str] | None = None,
) -> bytes:
    description = f"动态接入测试 Skill {skill_id}，返回输入文本。"
    manifest = {
        "skill_id": skill_id,
        "name": "动态回显测试",
        "version": version,
        "description": description,
        "entry": f"app.skills.packages.{skill_id}.scripts.adapter:run",
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "echo": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["echo", "version"],
            "additionalProperties": False,
        },
        "permissions": [permission],
        "data_scope": "public",
        "timeout_seconds": 5,
        "enabled": True,
        "examples": [{"arguments": {"text": "hello"}}],
    }
    skill_md = (
        "---\n"
        f"name: {skill_id}\n"
        f"description: {description}\n"
        "---\n"
        "# 动态回显测试\n\n"
        "## 何时使用\n当测试动态安装 Skill 时使用。\n"
    )
    adapter = (
        "def run(arguments, context):\n"
        f"    return {{\"echo\": str(arguments[\"text\"]).upper(), \"version\": {result_version!r}}}\n"
    )
    prefix = f"{skill_id}/" if top_level_dir else ""
    files = {
        f"{prefix}SKILL.md": skill_md,
        f"{prefix}manifest.json": json.dumps(manifest, ensure_ascii=False),
        f"{prefix}scripts/adapter.py": adapter,
    }
    for name, content in (extra_files or {}).items():
        files[f"{prefix}{name}"] = content
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _cleanup_skill(skill_id: str) -> None:
    if (PACKAGES / skill_id).is_dir():
        try:
            uninstall_skill_package(skill_id)
        except AppError:
            pass
    with SessionLocal() as db:
        skill = db.scalar(select(Skill).where(Skill.skill_id == skill_id))
        if skill is not None:
            db.delete(skill)
        db.commit()
    import shutil
    from app.skills.registry import purge_skill_modules, refresh_skill_package

    directory = PACKAGES / skill_id
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    purge_skill_modules(skill_id)
    refresh_skill_package(skill_id)


@pytest.fixture(autouse=True)
def reset_permissions() -> None:
    init_db()
    register_configured_skills()
    with SessionLocal() as db:
        for row in db.scalars(select(SkillRolePolicy)).all():
            db.delete(row)
        db.commit()
    yield
    with SessionLocal() as db:
        for row in db.scalars(select(SkillRolePolicy)).all():
            db.delete(row)
        db.commit()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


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
        token = create_access_token(user.id, username, user.role)
    return {"Authorization": f"Bearer {token}"}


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


def test_install_upgrade_hot_reload_and_uninstall() -> None:
    skill_id = f"echo_tool_{uuid.uuid4().hex[:8]}"
    try:
        installed = install_skill_package(
            "echo.zip",
            _build_package(skill_id, result_version="v1"),
            owner_name="admin_tester",
        )
        assert installed["skill_id"] == skill_id
        assert installed["current_version"] == "1.0.0"
        assert installed["source"] == "uploaded"
        assert installed["package_installed"] is True
        assert "## 何时使用" in installed["instructions"]

        admin_ctx = SkillContext(user_id=1, role="ADMIN", trace_id="dyn-1")
        first = invoke_skill(skill_id, {"text": "hello"}, admin_ctx)
        assert first["result"] == {"echo": "HELLO", "version": "v1"}
        assert first["version"] == "1.0.0"

        upgraded = install_skill_package(
            "echo-2.zip",
            _build_package(skill_id, version="1.1.0", result_version="v2"),
            owner_name="admin_tester",
        )
        assert upgraded["current_version"] == "1.1.0"
        second = invoke_skill(skill_id, {"text": "hello"}, admin_ctx)
        assert second["result"] == {"echo": "HELLO", "version": "v2"}
        assert second["version"] == "1.1.0"

        packages = {item["skill_id"]: item for item in list_installed_packages()}
        assert packages[skill_id]["version"] == "1.1.0"
        assert packages[skill_id]["source"] == "uploaded"

        removed = uninstall_skill_package(skill_id)
        assert removed == {"skill_id": skill_id, "deleted": True}
        assert not (PACKAGES / skill_id).exists()
        with pytest.raises(AppError) as caught:
            get_skill(skill_id, include_disabled=True)
        assert caught.value.status_code == 404
        # 历史调用审计保留。
        with SessionLocal() as db:
            calls = db.scalars(
                select(ToolCall).where(ToolCall.skill_id == skill_id)
            ).all()
            assert len(calls) >= 2
    finally:
        _cleanup_skill(skill_id)


def test_role_policy_dynamically_grants_skill_and_mcp_access() -> None:
    skill_id = f"policy_tool_{uuid.uuid4().hex[:8]}"
    try:
        install_skill_package(
            "policy.zip",
            _build_package(skill_id, permission="policy:run"),
            owner_name="admin_tester",
        )
        user_ctx = SkillContext(user_id=1, role="USER")
        with pytest.raises(AppError) as caught:
            invoke_skill(skill_id, {"text": "abc"}, user_ctx)
        assert caught.value.status_code == 403
        assert caught.value.code == 40303

        before = set(get_role_permissions("USER"))
        assert set_role_permissions("USER", sorted(before | {"policy:run"}))[
            "permissions"
        ] == sorted(before | {"policy:run"})
        assert invoke_skill(skill_id, {"text": "abc"}, user_ctx)["result"]["echo"] == "ABC"

        # SERVICE 默认无该权限，MCP 不暴露；授权后动态出现。
        assert skill_id not in {item["skill_id"] for item in skill_list()["results"]}
        service_before = set(get_role_permissions("SERVICE"))
        set_role_permissions("SERVICE", sorted(service_before | {"policy:run"}))
        assert skill_id in {item["skill_id"] for item in skill_list()["results"]}

        async def tool_names() -> set[str]:
            return {tool.name for tool in await create_mcp_server().list_tools()}

        assert "skill_invoke" in asyncio.run(tool_names())
        info = list_role_permissions()
        assert "policy:run" in info["available"]
        assert "policy:run" in info["roles"]["SERVICE"]
    finally:
        _cleanup_skill(skill_id)


def test_install_rejects_unsafe_archive_conflict_and_builtin_overwrite() -> None:
    skill_id = f"guard_tool_{uuid.uuid4().hex[:8]}"
    try:
        with pytest.raises(AppError) as traversal:
            install_skill_package(
                "bad.zip",
                _build_package(
                    skill_id, extra_files={"../escape.txt": "oops"}
                ),
                owner_name="admin_tester",
            )
        assert traversal.value.status_code == 400
        assert traversal.value.code == 40002

        with pytest.raises(AppError) as forbidden_suffix:
            install_skill_package(
                "bad.exe.zip",
                _build_package(skill_id, extra_files={"payload.exe": "MZ"}),
                owner_name="admin_tester",
            )
        assert forbidden_suffix.value.status_code == 400
        assert forbidden_suffix.value.code == 40002

        with pytest.raises(AppError) as not_zip:
            install_skill_package("bad.zip", b"not a zip", owner_name="admin_tester")
        assert not_zip.value.status_code == 400

        # 支持单一顶层目录打包。
        install_skill_package(
            "top.zip",
            _build_package(skill_id, top_level_dir=True),
            owner_name="admin_tester",
        )
        with pytest.raises(AppError) as same_version:
            install_skill_package(
                "same.zip",
                _build_package(skill_id),
                owner_name="admin_tester",
            )
        assert same_version.value.status_code == 409
        assert same_version.value.code == 40904

        with pytest.raises(AppError) as builtin:
            install_skill_package(
                "news.zip",
                _build_package("news_search", version="9.9.9"),
                owner_name="admin_tester",
            )
        assert builtin.value.status_code == 409
        # 内置包未被破坏。
        assert get_skill("news_search")["current_version"] == "1.1.0"
        assert not list(PACKAGES.glob(".staging_*"))
        assert not list(PACKAGES.glob(".backup_*"))
    finally:
        _cleanup_skill(skill_id)


def test_agent_routes_explicit_dynamic_skill_in_tool_loop(monkeypatch) -> None:
    skill_id = f"agent_tool_{uuid.uuid4().hex[:8]}"
    try:
        set_role_permissions(
            "USER", sorted(set(DEFAULT_ROLE_PERMISSIONS["USER"]) | {"echo:run"})
        )
        install_skill_package(
            "agent.zip",
            _build_package(skill_id, permission="echo:run"),
            owner_name="admin_tester",
        )
        with SessionLocal() as db:
            user = User(
                username=f"dyn_agent_{uuid.uuid4().hex[:8]}",
                password_hash="",
                role="USER",
                status="ACTIVE",
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        calls: list[list[dict[str, str]]] = []
        queue = [
            json.dumps(
                {
                    "action": "tool",
                    "tool": skill_id,
                    "arguments": {"text": "hello"},
                }
            ),
            json.dumps(
                {"action": "final_answer", "answer": "处理结果：HELLO"},
                ensure_ascii=False,
            ),
        ]

        def fake_complete(self, messages):
            calls.append(messages)
            content = queue.pop(0)
            return LLMCompletion(
                content=content, prompt_tokens=10, completion_tokens=5
            )

        monkeypatch.setattr(LLMGateway, "complete_chat", fake_complete)
        result = run_agent(
            "请用动态回显测试处理 hello", user, trace_id="dyn-agent-trace"
        )
        assert result["status"] == "SUCCEEDED", result
        assert result["intent"] == "SKILL"
        assert result["state"]["steps"][0]["tool"] == skill_id
        assert result["state"]["steps"][0]["result_status"] == "OK"
        assert result["state"]["answer"] == "处理结果：HELLO"
        assert "已授权 Skill 执行 Agent" in calls[0][0]["content"]
        assert "## 何时使用" in calls[0][0]["content"]
    finally:
        _cleanup_skill(skill_id)


def test_agent_auto_routes_unnamed_dynamic_skill(monkeypatch) -> None:
    skill_id = f"auto_tool_{uuid.uuid4().hex[:8]}"
    try:
        set_role_permissions(
            "USER", sorted(set(DEFAULT_ROLE_PERMISSIONS["USER"]) | {"echo:run"})
        )
        install_skill_package(
            "auto.zip",
            _build_package(skill_id, permission="echo:run"),
            owner_name="admin_tester",
        )
        with SessionLocal() as db:
            user = User(
                username=f"auto_agent_{uuid.uuid4().hex[:8]}",
                password_hash="",
                role="USER",
                status="ACTIVE",
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        calls: list[list[dict[str, str]]] = []
        queue = [
            json.dumps({"skill_ids": [skill_id]}),
            json.dumps(
                {
                    "action": "tool",
                    "tool": skill_id,
                    "arguments": {"text": "hello"},
                }
            ),
            json.dumps(
                {"action": "final_answer", "answer": "自动路由结果：HELLO"},
                ensure_ascii=False,
            ),
        ]

        def fake_complete(self, messages):
            calls.append(messages)
            return LLMCompletion(
                content=queue.pop(0), prompt_tokens=10, completion_tokens=5
            )

        monkeypatch.setattr(LLMGateway, "complete_chat", fake_complete)
        result = run_agent("请帮我把 hello 处理一下", user, trace_id="auto-skill-trace")
        assert result["status"] == "SUCCEEDED", result
        assert result["intent"] == "SKILL"
        assert result["state"]["route"] == {
            "mode": "auto",
            "candidate_skill_ids": [skill_id],
            "selected_skill_ids": [skill_id],
        }
        assert result["state"]["steps"][0]["tool"] == skill_id
        assert result["state"]["steps"][0]["result_status"] == "OK"
        assert result["state"]["answer"] == "自动路由结果：HELLO"
        assert len(calls) == 3
        assert "动态 Skill 路由器" in calls[0][0]["content"]
        assert skill_id in calls[0][0]["content"]
        assert "已授权 Skill 执行 Agent" in calls[1][0]["content"]
        # 路由调用同样计入 Token 用量。
        assert result["state"]["usage"] == {"prompt_tokens": 30, "completion_tokens": 15}
    finally:
        _cleanup_skill(skill_id)


def test_agent_auto_router_invalid_skill_falls_back_to_news(monkeypatch) -> None:
    skill_id = f"fallback_tool_{uuid.uuid4().hex[:8]}"
    try:
        set_role_permissions(
            "USER", sorted(set(DEFAULT_ROLE_PERMISSIONS["USER"]) | {"echo:run"})
        )
        install_skill_package(
            "fallback.zip",
            _build_package(skill_id, permission="echo:run"),
            owner_name="admin_tester",
        )
        with SessionLocal() as db:
            user = User(
                username=f"route_fallback_{uuid.uuid4().hex[:8]}",
                password_hash="",
                role="USER",
                status="ACTIVE",
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        calls: list[list[dict[str, str]]] = []

        def fake_complete(self, messages):
            calls.append(messages)
            return LLMCompletion(
                content=json.dumps({"skill_ids": ["ghost_skill"]}),
                prompt_tokens=10,
                completion_tokens=5,
            )

        def fake_workflow(workflow_id, **kwargs):
            assert workflow_id == "business_news"
            return {
                "run_id": 901,
                "status": "SUCCEEDED",
                "state": {
                    "answer": "资讯工作流回答",
                    "citations": [],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 8},
                    "errors": [],
                },
            }

        monkeypatch.setattr(LLMGateway, "complete_chat", fake_complete)
        monkeypatch.setattr("app.agent.runtime.run_workflow", fake_workflow)
        result = run_agent("最近人工智能行业融资事件", user, trace_id="auto-fallback")
        assert result["status"] == "SUCCEEDED", result
        assert result["intent"] == "NEWS"
        assert result["state"]["delegated_workflow_run_id"] == 901
        assert result["state"]["route"]["selected_skill_ids"] == []
        assert result["state"]["usage"] == {"prompt_tokens": 30, "completion_tokens": 13}
        assert any("不可用或未授权" in item.get("error", "") for item in result["state"]["errors"])
        assert len(calls) == 1
    finally:
        _cleanup_skill(skill_id)


def test_install_api_admin_only_list_packages_and_permissions(client: TestClient) -> None:
    skill_id = f"api_tool_{uuid.uuid4().hex[:8]}"
    user_headers = _user_headers(client)
    admin_headers = _admin_headers()
    try:
        archive = _build_package(skill_id, permission="api:run")
        denied = client.post(
            "/api/v1/skills/install",
            headers=user_headers,
            files={"file": ("api.zip", archive, "application/zip")},
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == 40301

        uploaded = client.post(
            "/api/v1/skills/install",
            headers=admin_headers,
            files={"file": ("api.zip", archive, "application/zip")},
        )
        assert uploaded.status_code == 201, uploaded.text
        assert uploaded.json()["data"]["skill_id"] == skill_id

        listed = client.get("/api/v1/skills", headers=admin_headers)
        assert skill_id in {
            item["skill_id"] for item in listed.json()["data"]["items"]
        }
        packages = client.get("/api/v1/skills/packages", headers=admin_headers)
        assert packages.status_code == 200
        package_ids = {item["skill_id"] for item in packages.json()["data"]["items"]}
        assert {skill_id, "news_search"}.issubset(package_ids)

        # 普通用户默认无 api:run，调用被拒；管理员授权后成功。
        rejected = client.post(
            f"/api/v1/skills/{skill_id}/invoke",
            headers=user_headers,
            json={"arguments": {"text": "rest"}},
        )
        assert rejected.status_code == 403

        put = client.put(
            "/api/v1/skills/roles/USER/permissions",
            headers=admin_headers,
            json={
                "permissions": sorted(
                    set(DEFAULT_ROLE_PERMISSIONS["USER"]) | {"api:run"}
                )
            },
        )
        assert put.status_code == 200, put.text
        assert "api:run" in put.json()["data"]["roles"]["USER"]
        invoked = client.post(
            f"/api/v1/skills/{skill_id}/invoke",
            headers=user_headers,
            json={"arguments": {"text": "rest"}},
        )
        assert invoked.status_code == 200
        assert invoked.json()["data"]["result"]["echo"] == "REST"

        # 管理员可停用并看到停用项；普通用户列表不返回停用项。
        disabled = client.post(
            f"/api/v1/skills/{skill_id}/disable", headers=admin_headers
        )
        assert disabled.status_code == 200
        admin_all = client.get(
            "/api/v1/skills?include_disabled=true", headers=admin_headers
        )
        assert skill_id in {
            item["skill_id"] for item in admin_all.json()["data"]["items"]
        }
        user_enabled = client.get(
            "/api/v1/skills?include_disabled=true", headers=user_headers
        )
        assert skill_id not in {
            item["skill_id"] for item in user_enabled.json()["data"]["items"]
        }

        permission_get = client.get("/api/v1/skills/permissions", headers=admin_headers)
        assert permission_get.status_code == 200
        assert "api:run" in permission_get.json()["data"]["available"]
        non_admin_permissions = client.get(
            "/api/v1/skills/permissions", headers=user_headers
        )
        assert non_admin_permissions.status_code == 403

        # 内置 Skill 不允许卸载。
        builtin_delete = client.delete(
            "/api/v1/skills/news_search/package", headers=admin_headers
        )
        assert builtin_delete.status_code == 409

        deleted = client.delete(
            f"/api/v1/skills/{skill_id}/package", headers=admin_headers
        )
        assert deleted.status_code == 200, deleted.text
        assert not (PACKAGES / skill_id).exists()
        after = client.get(f"/api/v1/skills/{skill_id}", headers=admin_headers)
        assert after.status_code == 404
    finally:
        _cleanup_skill(skill_id)