from __future__ import annotations

import pytest

from app.search import service as search_service
from app.search.base import SearchError, SearchNotConfigured, SearchResult


def test_search_web_interleaves_engines_and_dedupes_urls() -> None:
    class FakeProvider:
        is_configured = True

        def search(self, query: str, *, engine: str, limit: int) -> list[SearchResult]:
            if engine == "so360":
                return [
                    SearchResult(title="S1", url="https://www.example.com/a", engine="so360", rank=1),
                    SearchResult(title="S2", url="https://example.com/b", engine="so360", rank=2),
                ]
            return [
                SearchResult(title="B1", url="http://example.com/a#section", engine="baidu", rank=1),
                SearchResult(title="B2", url="https://example.com/c", engine="baidu", rank=2),
            ]

    results = search_service.search_web(
        "测试",
        engines=["so360", "baidu"],
        per_engine=2,
        max_results=10,
        provider=FakeProvider(),
    )

    assert [item.title for item in results] == ["S1", "S2", "B2"]


def test_search_web_keeps_working_when_one_engine_fails() -> None:
    class PartialProvider:
        is_configured = True

        def search(self, query: str, *, engine: str, limit: int) -> list[SearchResult]:
            if engine == "so360":
                raise SearchError("so360 down")
            return [SearchResult(title="B", url="https://example.com/b", engine="baidu", rank=1)]

    results = search_service.search_web(
        "测试",
        engines="so360,baidu",
        per_engine=1,
        provider=PartialProvider(),
    )
    assert [item.title for item in results] == ["B"]


def test_search_web_raises_when_all_engines_fail() -> None:
    class FailingProvider:
        is_configured = True

        def search(self, query: str, *, engine: str, limit: int) -> list[SearchResult]:
            raise SearchError(f"{engine} down")

    with pytest.raises(SearchError):
        search_service.search_web(
            "测试",
            engines="so360,baidu",
            provider=FailingProvider(),
        )


def test_search_web_raises_when_provider_not_configured() -> None:
    class UnconfiguredProvider:
        is_configured = False

        def search(self, query: str, *, engine: str, limit: int) -> list[SearchResult]:
            raise AssertionError("不应调用未配置的 provider")

    with pytest.raises(SearchNotConfigured):
        search_service.search_web("测试", provider=UnconfiguredProvider())
