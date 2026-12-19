"""LLM Gateway：业务代码只通过这里调用模型。

第一版先接本地 Ollama 原生 /api/chat（支持流式、usage 与 done_reason）。
后续在同一个 stream_chat 接口内加入外部 OpenAI-compatible 模型和路由。
"""

from __future__ import annotations

import json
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


class LLMGateway:
    def __init__(self, model: str | None = None) -> None:
        self.model = model or settings.ollama_model

    def _chat_url(self) -> str:
        base = settings.ollama_base_url.rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        if not base.endswith("/api"):
            base = f"{base}/api"
        return f"{base}/chat"

    def complete_chat(self, messages: list[dict[str, str]]) -> LLMCompletion:
        """工作流使用的非流式补全；聊天 SSE 仍使用 stream_chat。"""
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

    async def stream_chat(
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
