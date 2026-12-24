"""LLM Gateway：业务代码只通过这里调用模型。

支持两种后端，通过 ``LLM_PROVIDER`` 切换：
- ``ollama``：本地 Ollama 原生 /api/chat（支持流式、usage 与 done_reason）；
- ``external``：外部 OpenAI-compatible ``/chat/completions``（非流式与 SSE 流式）；
- ``auto``（默认）：配置了 ``EXTERNAL_LLM_BASE_URL`` 与 ``EXTERNAL_LLM_MODEL`` 时使用外部模型，
  否则回退本地 Ollama。

对外始终暴露同一个 ``complete_chat`` / ``stream_chat`` 接口与 ``LLMEvent`` / ``LLMCompletion``。
"""

from __future__ import annotations

import json
import math
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from app.core.config import settings


class LLMServiceError(RuntimeError):
    """模型服务不可用或返回错误。"""


@dataclass
class LLMEvent:
    type: str  # token / usage / done
    delta: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = "stop"


@dataclass
class LLMCompletion:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = "stop"


def _estimate_text_tokens(text: str) -> int:
    """无 usage 时的保守估算：ASCII 约 4 字符 1 token，非 ASCII 字符按 1 token。"""
    if not text:
        return 0
    ascii_count = sum(1 for ch in text if ord(ch) < 128)
    other_count = len(text) - ascii_count
    return max(1, math.ceil(ascii_count / 4) + other_count)


def _estimate_prompt_tokens(messages: list[dict[str, str]]) -> int:
    return max(
        1,
        sum(_estimate_text_tokens(str(item.get("content") or "")) + 4 for item in messages),
    )


def resolve_llm_provider(provider: str | None = None) -> str:
    """解析模型提供方；auto 仅在外部 URL 与模型名均非空时选择 external。"""
    value = str(provider or settings.llm_provider or "auto").strip().lower()
    if value in {"external", "openai", "openai_compatible", "openai-compatible"}:
        return "external"
    if value == "ollama":
        return "ollama"
    if value != "auto":
        raise LLMServiceError(f"不支持的 LLM_PROVIDER：{value}")
    if settings.external_llm_base_url.strip() and settings.external_llm_model.strip():
        return "external"
    return "ollama"


class LLMGateway:
    def __init__(
        self,
        model: str | None = None,
        *,
        provider: str | None = None,
    ) -> None:
        self.provider = resolve_llm_provider(provider)
        default_model = (
            settings.external_llm_model.strip()
            if self.provider == "external"
            else settings.ollama_model
        )
        self.model = model or default_model

    # ------------------------------------------------------------------ URLs
    def _chat_url(self) -> str:
        base = settings.ollama_base_url.rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        if not base.endswith("/api"):
            base = f"{base}/api"
        return f"{base}/chat"

    def _external_chat_url(self) -> str:
        base = settings.external_llm_base_url.strip().rstrip("/")
        if not base:
            raise LLMServiceError("未配置 external_llm_base_url，无法调用外部模型")
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1"):
            return f"{base}/chat/completions"
        return f"{base}/v1/chat/completions"

    def _external_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = settings.external_llm_api_key.strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _external_payload(
        self, messages: list[dict[str, str]], *, stream: bool
    ) -> dict[str, object]:
        if not self.model:
            raise LLMServiceError("未配置 external_llm_model，无法调用外部模型")
        payload: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
            "temperature": float(settings.llm_temperature),
            "max_tokens": int(settings.llm_max_tokens),
        }
        if stream and settings.external_llm_include_usage:
            payload["stream_options"] = {"include_usage": True}
        return payload

    def _external_timeout(self) -> httpx.Timeout:
        read_timeout = max(30.0, float(settings.external_llm_timeout_seconds))
        return httpx.Timeout(
            connect=10.0, read=read_timeout, write=30.0, pool=10.0
        )

    # ------------------------------------------------------------ complete
    def complete_chat(self, messages: list[dict[str, str]]) -> LLMCompletion:
        """工作流使用的非流式补全；聊天 SSE 仍使用 stream_chat。"""
        if self.provider == "external":
            return self._complete_external(messages)
        return self._complete_ollama(messages)

    def _complete_ollama(self, messages: list[dict[str, str]]) -> LLMCompletion:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": settings.llm_think,
            "options": {
                "num_ctx": settings.llm_num_ctx,
                "num_predict": settings.llm_max_tokens,
                "temperature": settings.llm_temperature,
            },
        }
        try:
            response = httpx.post(
                self._chat_url(),
                json=payload,
                timeout=httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0),
            )
            if response.status_code >= 400:
                raise LLMServiceError(
                    f"Ollama HTTP {response.status_code}: {response.text[:500]}"
                )
            data = response.json()
        except LLMServiceError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMServiceError(f"连接或解析 Ollama 响应失败：{exc}") from exc
        if data.get("error"):
            raise LLMServiceError(str(data["error"]))
        if not data.get("done"):
            raise LLMServiceError("Ollama 非流式响应缺少 done 标记")
        return LLMCompletion(
            content=str((data.get("message") or {}).get("content") or ""),
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
            finish_reason=str(data.get("done_reason") or "stop"),
        )

    def _complete_external(self, messages: list[dict[str, str]]) -> LLMCompletion:
        payload = self._external_payload(messages, stream=False)
        try:
            response = httpx.post(
                self._external_chat_url(),
                headers=self._external_headers(),
                json=payload,
                timeout=self._external_timeout(),
            )
            if response.status_code >= 400:
                raise LLMServiceError(
                    f"外部模型 HTTP {response.status_code}: {response.text[:500]}"
                )
            data = response.json()
        except LLMServiceError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMServiceError(f"连接或解析外部模型响应失败：{exc}") from exc
        if not isinstance(data, dict):
            raise LLMServiceError("外部模型响应不是 JSON 对象")
        if data.get("error"):
            error = data["error"]
            if isinstance(error, dict):
                error = error.get("message") or json.dumps(error, ensure_ascii=False)
            raise LLMServiceError(str(error))
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMServiceError("外部模型响应缺少 choices")
        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict)
            )
        usage = data.get("usage") or {}
        if not isinstance(usage, dict):
            usage = {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        if not usage:
            prompt_tokens = _estimate_prompt_tokens(messages)
            completion_tokens = _estimate_text_tokens(str(content or ""))
        return LLMCompletion(
            content=str(content or ""),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            finish_reason=str(choice.get("finish_reason") or "stop"),
        )

    # -------------------------------------------------------------- stream
    async def stream_chat(
        self, messages: list[dict[str, str]]
    ) -> AsyncIterator[LLMEvent]:
        if self.provider == "external":
            async for event in self._stream_external(messages):
                yield event
            return
        async for event in self._stream_ollama(messages):
            yield event

    async def _stream_ollama(
        self, messages: list[dict[str, str]]
    ) -> AsyncIterator[LLMEvent]:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "think": settings.llm_think,
            "options": {
                "num_ctx": settings.llm_num_ctx,
                "num_predict": settings.llm_max_tokens,
                "temperature": settings.llm_temperature,
            },
        }
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)
        url = self._chat_url()

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", "replace")
                        raise LLMServiceError(
                            f"Ollama HTTP {response.status_code}: {body[:500]}"
                        )

                    done_received = False
                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if data.get("error"):
                            raise LLMServiceError(str(data["error"]))

                        message = data.get("message") or {}
                        content = message.get("content") or ""
                        if content:
                            yield LLMEvent(type="token", delta=content)

                        if data.get("done"):
                            done_received = True
                            prompt_tokens = int(data.get("prompt_eval_count") or 0)
                            completion_tokens = int(data.get("eval_count") or 0)
                            yield LLMEvent(
                                type="usage",
                                prompt_tokens=prompt_tokens,
                                completion_tokens=completion_tokens,
                            )
                            yield LLMEvent(
                                type="done",
                                finish_reason=str(data.get("done_reason") or "stop"),
                            )
                            return

                    if not done_received:
                        raise LLMServiceError("Ollama 流提前结束，未收到 done 标记")
        except LLMServiceError:
            raise
        except httpx.HTTPError as exc:
            raise LLMServiceError(f"连接 Ollama 失败：{exc}") from exc

    async def _stream_external(
        self, messages: list[dict[str, str]]
    ) -> AsyncIterator[LLMEvent]:
        url = self._external_chat_url()
        payload = self._external_payload(messages, stream=True)
        headers = self._external_headers()
        timeout = self._external_timeout()
        prompt_tokens = 0
        completion_tokens = 0
        finish_reason = "stop"
        done_received = False
        usage_seen = False
        completion_parts: list[str] = []

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST", url, headers=headers, json=payload
                ) as response:
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", "replace")
                        raise LLMServiceError(
                            f"外部模型 HTTP {response.status_code}: {body[:500]}"
                        )
                    async for raw_line in response.aiter_lines():
                        line = raw_line.strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        data_text = line[5:].strip()
                        if data_text == "[DONE]":
                            done_received = True
                            break
                        try:
                            data = json.loads(data_text)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(data, dict):
                            continue
                        if data.get("error"):
                            error = data["error"]
                            if isinstance(error, dict):
                                error = error.get("message") or json.dumps(
                                    error, ensure_ascii=False
                                )
                            raise LLMServiceError(str(error))
                        usage = data.get("usage")
                        if isinstance(usage, dict) and usage:
                            usage_seen = True
                            prompt_tokens = int(usage.get("prompt_tokens") or 0)
                            completion_tokens = int(
                                usage.get("completion_tokens") or 0
                            )
                        choices = data.get("choices") or []
                        if not choices or not isinstance(choices[0], dict):
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        content = delta.get("content")
                        if isinstance(content, list):
                            content = "".join(
                                str(part.get("text") or "")
                                for part in content
                                if isinstance(part, dict)
                            )
                        if content:
                            text = str(content)
                            completion_parts.append(text)
                            yield LLMEvent(type="token", delta=text)
                        if choice.get("finish_reason") is not None:
                            finish_reason = str(choice.get("finish_reason") or "stop")
                            done_received = True
        except LLMServiceError:
            raise
        except httpx.HTTPError as exc:
            raise LLMServiceError(f"连接外部模型失败：{exc}") from exc

        if not done_received:
            raise LLMServiceError("外部模型流提前结束，未收到完成标记")
        if not usage_seen:
            # 部分兼容服务不返回 usage：按字符保守估算，避免结算为 0。
            prompt_tokens = _estimate_prompt_tokens(messages)
            completion_tokens = _estimate_text_tokens("".join(completion_parts))
        yield LLMEvent(
            type="usage",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        yield LLMEvent(type="done", finish_reason=finish_reason)