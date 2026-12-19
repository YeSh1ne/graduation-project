"""通用搜索结果与异常定义。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Protocol


@dataclass(slots=True)
class SearchResult:
    """一条搜索引擎结果，保留来源与原始链接用于引用追溯。"""

    title: str
    url: str
    snippet: str = ""
    engine: str = ""
    rank: int = 0
    source: str = ""
    published_hint: str | None = None
    platform: str = ""

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class SearchError(RuntimeError):
    """搜索服务请求失败。"""


class SearchNotConfigured(SearchError):
    """搜索服务缺少 API Key 或配置。"""


class SearchProvider(Protocol):
    def search(
        self, query: str, *, engine: str, limit: int
    ) -> list[SearchResult]: ...
