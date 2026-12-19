"""第三方消息投递适配器；MVP 仅支持飞书自定义机器人。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import settings

_FEISHU_PATH = "/open-apis/bot/v2/hook/"


class NotificationError(Exception):
    pass


def validate_feishu_webhook(value: str) -> str:
    webhook = value.strip()
    parsed = urlparse(webhook)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "open.feishu.cn"
        or not parsed.path.startswith(_FEISHU_PATH)
        or len(parsed.path) <= len(_FEISHU_PATH)
        or parsed.username
        or parsed.password
    ):
        raise ValueError("仅支持有效的飞书自定义机器人 HTTPS Webhook")
    return webhook


def mask_webhook(webhook: str) -> str:
    tail = webhook.rsplit("/", 1)[-1]
    return f"https://open.feishu.cn/.../****{tail[-4:]}"


def _signature(secret: str, timestamp: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(string_to_sign, b"", digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def build_feishu_payload(report: str, secret: str = "") -> dict[str, Any]:
    payload: dict[str, Any] = {
        "msg_type": "text",
        "content": {"text": report[:15000]},
    }
    if secret:
        timestamp = str(int(time.time()))
        payload.update(
            {"timestamp": timestamp, "sign": _signature(secret, timestamp)}
        )
    return payload


def send_feishu(webhook: str, report: str, secret: str = "") -> str:
    """发送一次请求；调用方负责持久化尝试次数和失败状态。"""
    try:
        response = httpx.post(
            webhook,
            json=build_feishu_payload(report, secret),
            timeout=settings.delivery_timeout_seconds,
        )
        response.raise_for_status()
        result = response.json()
    except Exception as exc:
        raise NotificationError(f"飞书请求失败：{type(exc).__name__}") from exc
    code = result.get("code", result.get("StatusCode"))
    if code not in (0, "0", None):
        message = str(result.get("msg") or result.get("StatusMessage") or "未知错误")
        raise NotificationError(f"飞书返回错误：{code} {message[:160]}")
    if code is None and result.get("success") is not True:
        raise NotificationError("飞书响应缺少成功状态")
    return str(result.get("msg") or result.get("StatusMessage") or "ok")[:160]
