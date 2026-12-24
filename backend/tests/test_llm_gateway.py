"""外部 OpenAI-compatible 模型网关测试（全部使用 HTTP 替身，不访问真实网络）。"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.core.config import settings
from app.services.llm_gateway import LLMGateway, LLMServiceError, resolve_llm_provider


class FakeSyncResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text or json.dumps(payload or {}, ensure_ascii=False)

    def json(self) -> dict:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class FakeStreamResponse:
    def __init__(self, lines: list[str], *, status_code: int = 200, body: bytes = b"") -> None:
        self.lines = lines
        self.status_code = status_code
        self.body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def aread(self) -> bytes:
        return self.body

    async def aiter_lines(self):
        for line in self.lines:
            yield line


class FakeAsyncClient:
    captured: dict = {}
    pending_lines: list[str] = []

    def __init__(self, timeout=None) -> None:
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def stream(self, method: str, url: str, **kwargs):
        FakeAsyncClient.captured = {"method": method, "url": url, **kwargs}
        return FakeStreamResponse(FakeAsyncClient.pending_lines)


def _configure_external(monkeypatch: pytest.MonkeyPatch, **overrides) -> None:
    values = {
        "llm_provider": "external",
        "external_llm_base_url": "https://llm.example.test/v1",
        "external_llm_api_key": "sk-test-key",
        "external_llm_model": "example-chat-model",
        "external_llm_timeout_seconds": 120.0,
        "external_llm_include_usage": True,
        "llm_temperature": 0.2,
        "llm_max_tokens": 256,
    }
    values.update(overrides)
    for key, value in values.items():
        monkeypatch.setattr(settings, key, value)


def test_provider_auto_selects_external_only_when_configured(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "external_llm_base_url", "")
    monkeypatch.setattr(settings, "external_llm_model", "")
    assert resolve_llm_provider() == "ollama"
    gateway = LLMGateway()
    assert gateway.provider == "ollama"

    monkeypatch.setattr(settings, "external_llm_base_url", "https://llm.example.test/v1")
    monkeypatch.setattr(settings, "external_llm_model", "example-chat-model")
    assert resolve_llm_provider() == "external"
    gateway = LLMGateway()
    assert gateway.provider == "external"
    assert gateway.model == "example-chat-model"

    monkeypatch.setattr(settings, "external_llm_base_url", "https://llm.example.test/v1")
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    assert resolve_llm_provider() == "ollama"


def test_external_complete_chat_payload_and_usage(monkeypatch) -> None:
    _configure_external(monkeypatch)
    captured: dict = {}

    def fake_post(url, *, headers=None, json=None, timeout=None):
        captured.update(
            {"url": url, "headers": headers, "json": json, "timeout": timeout}
        )
        return FakeSyncResponse(
            200,
            {
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "外部模型回答"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 7},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    gateway = LLMGateway()
    completion = gateway.complete_chat([{"role": "user", "content": "你好"}])

    assert completion.content == "外部模型回答"
    assert completion.prompt_tokens == 12
    assert completion.completion_tokens == 7
    assert completion.finish_reason == "stop"
    assert captured["url"] == "https://llm.example.test/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-test-key"
    assert captured["json"]["model"] == "example-chat-model"
    assert captured["json"]["stream"] is False
    assert captured["json"]["max_tokens"] == 256
    assert captured["json"]["messages"] == [{"role": "user", "content": "你好"}]


def test_external_complete_chat_supports_full_url_and_no_api_key(monkeypatch) -> None:
    _configure_external(
        monkeypatch,
        external_llm_base_url="https://llm.example.test/custom/chat/completions",
        external_llm_api_key="",
    )
    captured: dict = {}

    def fake_post(url, *, headers=None, json=None, timeout=None):
        captured.update({"url": url, "headers": headers})
        return FakeSyncResponse(
            200,
            {
                "choices": [{"message": {"content": "ok"}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    completion = LLMGateway().complete_chat([{"role": "user", "content": "hi"}])
    assert captured["url"] == "https://llm.example.test/custom/chat/completions"
    assert "Authorization" not in captured["headers"]
    assert completion.finish_reason == "length"


def test_external_complete_chat_http_error_raises(monkeypatch) -> None:
    _configure_external(monkeypatch)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeSyncResponse(
            401, {"error": {"message": "invalid api key"}}, text='{"error":"invalid"}'
        ),
    )
    with pytest.raises(LLMServiceError, match="外部模型 HTTP 401"):
        LLMGateway().complete_chat([{"role": "user", "content": "hi"}])


def test_external_stream_chat_parses_sse_tokens_usage_and_done(monkeypatch) -> None:
    _configure_external(monkeypatch)
    lines = [
        'data: {"choices":[{"delta":{"role":"assistant","content":""},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"你"},"finish_reason":null}]}',
        "",
        'data: {"choices":[{"delta":{"content":"好"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
        'data: {"choices":[],"usage":{"prompt_tokens":9,"completion_tokens":2}}',
        "data: [DONE]",
    ]

    def fake_async_client(timeout=None):
        FakeAsyncClient.captured = {"timeout": timeout}
        FakeAsyncClient.pending_lines = lines
        return FakeAsyncClient(timeout=timeout)

    monkeypatch.setattr(httpx, "AsyncClient", fake_async_client)
    gateway = LLMGateway()

    async def collect():
        return [event async for event in gateway.stream_chat([{"role": "user", "content": "你好"}])]

    events = asyncio.run(collect())
    assert [e.delta for e in events if e.type == "token"] == ["你", "好"]
    usage = [e for e in events if e.type == "usage"][0]
    assert (usage.prompt_tokens, usage.completion_tokens) == (9, 2)
    done = [e for e in events if e.type == "done"][0]
    assert done.finish_reason == "stop"
    captured = FakeAsyncClient.captured
    assert captured["url"] == "https://llm.example.test/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-test-key"
    assert captured["json"]["stream"] is True
    assert captured["json"]["stream_options"] == {"include_usage": True}


def test_external_stream_chat_estimates_usage_when_missing(monkeypatch) -> None:
    _configure_external(monkeypatch, external_llm_include_usage=False)
    lines = [
        'data: {"choices":[{"delta":{"content":"hello world"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
        "data: [DONE]",
    ]

    def fake_async_client(timeout=None):
        FakeAsyncClient.captured = {"timeout": timeout}
        FakeAsyncClient.pending_lines = lines
        return FakeAsyncClient(timeout=timeout)

    monkeypatch.setattr(httpx, "AsyncClient", fake_async_client)

    async def collect():
        return [
            event
            async for event in LLMGateway().stream_chat(
                [{"role": "user", "content": "hi"}]
            )
        ]

    events = asyncio.run(collect())
    assert "".join(e.delta for e in events if e.type == "token") == "hello world"
    usage = [e for e in events if e.type == "usage"][0]
    assert usage.prompt_tokens > 0
    assert usage.completion_tokens > 0
    assert "stream_options" not in FakeAsyncClient.captured["json"]


def test_external_stream_chat_missing_done_raises(monkeypatch) -> None:
    _configure_external(monkeypatch)
    lines = ['data: {"choices":[{"delta":{"content":"半截"},"finish_reason":null}]}']

    def fake_async_client(timeout=None):
        FakeAsyncClient.captured = {"timeout": timeout}
        FakeAsyncClient.pending_lines = lines
        return FakeAsyncClient(timeout=timeout)

    monkeypatch.setattr(httpx, "AsyncClient", fake_async_client)

    async def collect():
        return [
            event
            async for event in LLMGateway().stream_chat(
                [{"role": "user", "content": "hi"}]
            )
        ]

    with pytest.raises(LLMServiceError, match="提前结束"):
        asyncio.run(collect())