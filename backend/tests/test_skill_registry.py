from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.db import init_db
from app.mcp_server.server import create_mcp_server, skill_list
from app.search.base import SearchResult
from app.skills.base import SkillContext
from app.skills.registry import (
    activate_skill_version,
    get_skill,
    invoke_skill,
    list_skill_calls,
    list_skill_versions,
    list_skills,
    register_configured_skills,
    register_manifest,
    set_skill_enabled,
)

MANIFESTS = Path(__file__).resolve().parents[1] / "app" / "skills" / "manifests"
CONTEXT = SkillContext(user_id=1, role="USER", trace_id="skill-test-trace")


@pytest.fixture(autouse=True)
def configured_skills():
    init_db()
    register_configured_skills()


def _manifest(name: str = "news_search") -> dict:
    return json.loads((MANIFESTS / f"{name}.json").read_text(encoding="utf-8"))


def _news_result() -> dict:
    return {
        "query": "人工智能",
        "mode": "search",
        "count": 0,
        "results": [],
        "search_results": 0,
        "ingested_documents": 0,
        "errors": [],
    }


def test_builtins_register_and_expose_schemas() -> None:
    items = list_skills()
    by_id = {item["skill_id"]: item for item in items}

    assert {"news_search", "cs_faq"}.issubset(by_id)
    assert by_id["news_search"]["input_schema"]["required"] == ["query"]
    assert by_id["cs_faq"]["output_schema"]["required"] == ["query", "count", "results"]
    assert get_skill("news_search")["current_version"] == "1.0.0"


def test_news_skill_invokes_adapter_and_records_version(monkeypatch) -> None:
    def fake_search(query, *, category, per_engine, max_results):
        assert category == "business_news"
        return [
            SearchResult(
                title="离线资讯",
                url="https://example.com/news",
                engine="baidu",
                rank=1,
            )
        ]

    monkeypatch.setattr("app.skills.news_search.search_web", fake_search)
    outcome = invoke_skill(
        "news_search", {"query": "人工智能", "limit": 1}, CONTEXT
    )

    assert outcome["status"] == "OK"
    assert outcome["version"] == "1.0.0"
    assert outcome["result"]["results"][0]["title"] == "离线资讯"
    call = list_skill_calls("news_search")[0]
    assert call["status"] == "OK"
    assert call["version"] == "1.0.0"
    assert call["trace_id"] == "skill-test-trace"


def test_invalid_input_is_rejected_and_audited() -> None:
    with pytest.raises(AppError) as caught:
        invoke_skill("news_search", {"query": "x", "limit": 99}, CONTEXT)

    assert caught.value.status_code == 400
    assert caught.value.code == 40005
    assert list_skill_calls("news_search")[0]["status"] == "ERROR"


def test_disabled_skill_cannot_be_listed_or_called() -> None:
    set_skill_enabled("cs_faq", False)
    try:
        register_configured_skills()
        assert get_skill("cs_faq", include_disabled=True)["enabled"] is False
        assert "cs_faq" not in {item["skill_id"] for item in list_skills()}
        with pytest.raises(AppError) as caught:
            invoke_skill("cs_faq", {"query": "退货"}, CONTEXT)
        assert caught.value.status_code == 409
    finally:
        set_skill_enabled("cs_faq", True)


def test_new_version_and_rollback_keep_history() -> None:
    payload = _manifest()
    payload["version"] = "1.1.0"
    payload["description"] = "用于版本切换测试的商业资讯搜索。"
    register_manifest(payload)
    try:
        assert get_skill("news_search")["current_version"] == "1.1.0"
        activate_skill_version("news_search", "1.0.0")
        assert get_skill("news_search")["current_version"] == "1.0.0"
        versions = list_skill_versions("news_search")
        assert {item["version"] for item in versions} >= {"1.0.0", "1.1.0"}
        assert sum(item["current"] for item in versions) == 1
    finally:
        activate_skill_version("news_search", "1.0.0")


def test_registry_rejects_entry_outside_skill_package() -> None:
    payload = _manifest()
    payload["entry"] = "app.search.service:search_web"
    with pytest.raises(AppError) as caught:
        register_manifest(payload)
    assert caught.value.status_code == 400
    assert caught.value.code == 40002


def test_skill_timeout_is_recorded(monkeypatch) -> None:
    payload = _manifest()
    payload.update({"skill_id": "slow_skill_test", "timeout_seconds": 0.01})
    register_manifest(payload)

    def slow_run(arguments, context):
        time.sleep(0.08)
        return _news_result()

    monkeypatch.setattr("app.skills.news_search.run", slow_run)
    with pytest.raises(AppError) as caught:
        invoke_skill("slow_skill_test", {"query": "人工智能"}, CONTEXT)

    assert caught.value.status_code == 504
    assert list_skill_calls("slow_skill_test")[0]["status"] == "TIMEOUT"


def test_skill_output_schema_is_enforced(monkeypatch) -> None:
    payload = _manifest()
    payload["skill_id"] = "bad_output_test"
    register_manifest(payload)
    monkeypatch.setattr("app.skills.news_search.run", lambda *args: {"wrong": True})

    with pytest.raises(AppError) as caught:
        invoke_skill("bad_output_test", {"query": "人工智能"}, CONTEXT)

    assert caught.value.status_code == 500
    assert caught.value.code == 50005
    assert list_skill_calls("bad_output_test")[0]["status"] == "ERROR"


def test_faq_skill_limits_document_categories(monkeypatch) -> None:
    monkeypatch.setattr("app.skills.cs_faq.retrieve", lambda *args, **kwargs: [])
    outcome = invoke_skill("cs_faq", {"query": "如何退货", "top_k": 2}, CONTEXT)
    assert outcome["result"] == {"query": "如何退货", "count": 0, "results": []}


def test_mcp_exposes_dynamic_skill_tools() -> None:
    async def tool_names() -> set[str]:
        return {tool.name for tool in await create_mcp_server().list_tools()}

    names = asyncio.run(tool_names())
    assert {"skill_list", "skill_invoke"}.issubset(names)
    listed = skill_list()
    assert listed["count"] >= 2
    assert {item["skill_id"] for item in listed["results"]} >= {
        "news_search",
        "cs_faq",
    }
