"""文本清洗、去重哈希与切片。"""

from __future__ import annotations

import hashlib
import re

_BOUNDARY_CHARS = "。！？；.!?;\n"


def clean_text(text: str) -> str:
    """规整空白，去掉空行；尽量保留原文中的换行边界。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    lines: list[str] = []
    for line in text.split("\n"):
        line = re.sub(r"[ \t\u3000]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def sha256_text(text: str) -> str:
    return hashlib.sha256(clean_text(text).encode("utf-8")).hexdigest()


def split_chunks(
    text: str, chunk_size: int = 400, overlap: int = 80
) -> list[str]:
    """按字符切片，优先在句末断开，同时保留 overlap 字符的重叠。

    单块长度不超过 chunk_size；当窗口末尾附近存在句号/问号/换行时，
    提前在标点后断开，减少一句话被切碎的情况。
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size 必须大于 0")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap 必须满足 0 <= overlap < chunk_size")

    text = clean_text(text)
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    total = len(text)
    boundary_threshold = int(chunk_size * 0.6)

    while start < total:
        end = min(start + chunk_size, total)
        if end < total:
            window = text[start:end]
            boundary = max(window.rfind(char) for char in _BOUNDARY_CHARS)
            if boundary >= boundary_threshold:
                end = start + boundary + 1

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= total:
            break
        start = max(start + 1, end - overlap)

    return chunks
