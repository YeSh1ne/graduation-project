"""第三方投递配置的服务端加密，避免在数据库和接口中暴露 Webhook。"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet

from app.core.config import settings


def _fernet() -> Fernet:
    configured = settings.delivery_encryption_key.strip()
    key = configured.encode("utf-8") if configured else base64.urlsafe_b64encode(
        hashlib.sha256(f"delivery:{settings.jwt_secret}".encode("utf-8")).digest()
    )
    return Fernet(key)


def encrypt_config(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return _fernet().encrypt(raw.encode("utf-8")).decode("ascii")


def decrypt_config(ciphertext: str) -> dict[str, Any]:
    payload = json.loads(_fernet().decrypt(ciphertext.encode("ascii")))
    if not isinstance(payload, dict):
        raise ValueError("投递配置格式无效")
    return payload
