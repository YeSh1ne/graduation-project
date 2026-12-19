"""回答正文引用的来源筛选。"""

from __future__ import annotations

import re
from typing import Any

_CITATION_INDEX_RE = re.compile(r"[\[【]\s*(\d+)\s*[\]】]")


def select_used_citations(
    answer: str,
    citations: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """只返回回答正文中实际以 [编号]/【编号】引用到的来源。"""
    if not answer or not citations:
        return []
    used_indices = {int(value) for value in _CITATION_INDEX_RE.findall(answer)}
    if not used_indices:
        return []

    selected: list[dict[str, Any]] = []
    for citation in citations:
        try:
            index = int(citation.get("index"))
        except (TypeError, ValueError):
            continue
        if index in used_indices:
            selected.append(citation)
    return selected
