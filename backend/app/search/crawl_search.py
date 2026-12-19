"""无 API Key 的爬虫搜索：支持 360 与实验性百度结果页。"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.search.baidu import BaiduCrawlProvider
from app.search.base import SearchError, SearchResult

logger = logging.getLogger(__name__)

SUPPORTED_ENGINES = frozenset({"so360", "baidu"})
_ENGINE_ALIASES = {
    "360": "so360",
    "so": "so360",
    "so360": "so360",
    "baidu": "baidu",
    "百度": "baidu",
}
_SKIP_HOST_SUFFIXES = ("so.com", "360.cn")
_DATE_PREFIX = re.compile(
    r"^\s*(?P<date>"
    r"\d{4}年\d{1,2}月\d{1,2}日(?:\s*\d{1,2}:\d{2})?"
    r"|\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s*\d{1,2}:\d{2})?"
    r"|\d{1,2}月\d{1,2}日(?:\s*\d{1,2}:\d{2})?"
    r")\s*[-—–~]\s*"
)


def _clean(text: str) -> str:
    return " ".join((text or "").replace("\xa0", " ").split())


def _host_skipped(host: str) -> bool:
    normalized = host.lower().rstrip(".")
    return any(
        normalized == suffix or normalized.endswith(f".{suffix}")
        for suffix in _SKIP_HOST_SUFFIXES
    )


def _split_published_hint(snippet: str) -> tuple[str, str | None]:
    """360 的结果摘要常以“日期 - 摘要”开头，拆出日期用于引用展示。"""
    match = _DATE_PREFIX.match(snippet)
    if match is None:
        return snippet.strip(), None
    return snippet[match.end() :].strip(), _clean(match.group("date"))


def _snippet_from_block_text(block) -> str:
    """部分结果没有 .res-desc，摘要混在结果块的正文文本里。

    复制结果块后去掉标题、链接信息、脚本和样式，再清掉末尾的“反馈/举报”，
    避免把标题和来源域名当作摘要重复送入知识库。
    """
    fragment = BeautifulSoup(str(block), "lxml")
    for node in fragment.select("h3, .g-linkinfo, script, style"):
        node.decompose()
    text = _clean(fragment.get_text(" ", strip=True))
    return re.sub(r"\s*(?:反馈|举报)\s*$", "", text).strip()


class CrawlSearchProvider:
    """抓取 360 或百度公开搜索 HTML，不依赖搜索 API Key。

    360 只接受直接暴露真实 URL 的结果；百度是实验性适配，额外解析其
    ``/link`` 跳转。两种模式都不绕过验证码或访问控制。
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        client: httpx.Client | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.base_url = base_url
        self._requested_user_agent = user_agent
        self.timeout = (
            timeout if timeout is not None else settings.search_timeout_seconds
        )
        self._client = client
        self.user_agent = user_agent or settings.search_fetch_user_agent

    @property
    def is_configured(self) -> bool:
        return True

    @staticmethod
    def _normalize_engine(engine: str) -> str:
        normalized = _ENGINE_ALIASES.get(
            engine.strip().lower(), engine.strip().lower()
        )
        if normalized not in SUPPORTED_ENGINES:
            raise SearchError(
                f"爬虫搜索暂不支持搜索引擎：{engine}。当前可用：baidu、so360"
            )
        return normalized

    def build_params(
        self, query: str, *, engine: str, limit: int
    ) -> dict[str, Any]:
        normalized_engine = self._normalize_engine(engine)
        if normalized_engine == "baidu":
            return {"wd": query.strip(), "rn": max(1, min(int(limit), 50))}
        return {"q": query.strip()}

    def search(
        self, query: str, *, engine: str, limit: int
    ) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        normalized_engine = self._normalize_engine(engine)
        if normalized_engine == "baidu":
            return BaiduCrawlProvider(
                base_url=self.base_url or "https://www.baidu.com/s",
                timeout=self.timeout,
                client=self._client,
                user_agent=self._requested_user_agent,
            ).search(query, engine="baidu", limit=limit)
        params = self.build_params(
            query, engine=normalized_engine, limit=limit
        )
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        try:
            if self._client is not None:
                response = self._client.get(
                    self.base_url or "https://www.so.com/s", params=params, headers=headers
                )
            else:
                with httpx.Client(
                    timeout=self.timeout, follow_redirects=True
                ) as client:
                    response = client.get(
                        self.base_url or "https://www.so.com/s", params=params, headers=headers
                    )
        except httpx.HTTPError as exc:
            raise SearchError(f"360 搜索请求失败：{exc}") from exc

        if response.status_code >= 400:
            raise SearchError(f"360 搜索返回 HTTP {response.status_code}")

        soup = BeautifulSoup(response.text, "lxml")
        has_results = bool(soup.select(".res-list"))
        page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        if not has_results:
            if "访问异常" in page_title or "访问受限" in page_title:
                raise SearchError("360 搜索访问异常，请稍后再试或降低频率")
            if (
                "安全验证" in page_title
                or "验证码" in page_title
                or "captcha" in page_title.lower()
            ):
                raise SearchError("360 搜索触发安全验证，请稍后再试或降低频率")

        return self.parse_html(
            response.text, engine=normalized_engine, limit=limit
        )

    @staticmethod
    def parse_html(
        html: str, *, engine: str = "so360", limit: int = 10
    ) -> list[SearchResult]:
        if engine.strip().lower() == "baidu":
            return BaiduCrawlProvider(resolve_delay=0).parse_html(
                html, limit=limit
            )
        soup = BeautifulSoup(html, "lxml")
        results: list[SearchResult] = []
        seen: set[str] = set()
        safe_limit = max(1, int(limit))

        for block in soup.select(".res-list"):
            if len(results) >= safe_limit:
                break
            anchor = block.select_one("h3 a")
            if anchor is None:
                continue

            raw_url = str(
                anchor.get("data-mdurl")
                or anchor.get("data-url")
                or anchor.get("href")
                or ""
            ).strip()
            if not raw_url:
                continue
            if raw_url.startswith("//"):
                raw_url = f"https:{raw_url}"
            url = urljoin("https://www.so.com/", raw_url)
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            if parts.scheme not in {"http", "https"} or not host:
                continue
            if _host_skipped(host):
                continue

            dedupe_key = url.split("#", 1)[0].rstrip("/")
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            title = _clean(anchor.get_text("", strip=True)) or url
            description = block.select_one(".res-desc")
            snippet = (
                _clean(description.get_text("", strip=True))
                if description is not None
                else ""
            )
            if not snippet:
                snippet = _snippet_from_block_text(block)
            snippet, published_hint = _split_published_hint(snippet)

            source_el = block.select_one(".g-linkinfo cite")
            source = (
                _clean(source_el.get_text("", strip=True))
                if source_el is not None
                else ""
            )
            if not source:
                info_el = block.select_one(".g-linkinfo")
                if info_el is not None:
                    source = _clean(info_el.get_text("", strip=True))
            if not source:
                source = host

            results.append(
                SearchResult(
                    title=title[:300],
                    url=url,
                    snippet=snippet[:500],
                    engine=engine,
                    rank=len(results) + 1,
                    source=source,
                    published_hint=published_hint,
                )
            )

        return results
