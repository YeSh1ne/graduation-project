"""无 API Key 的百度公开搜索结果页爬虫（实验性）。

百度 robots.txt 禁止通用爬虫，且页面结构、访问控制和验证码可能变化。
本模块只用于用户明确选择的低频实验场景，不绕过验证码或访问控制；
生产或合规敏感环境应改用获得授权的搜索服务。
"""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.search.base import SearchError, SearchResult
from app.search.crawler import is_safe_public_url

logger = logging.getLogger(__name__)

SUPPORTED_ENGINES = frozenset({"baidu"})
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}


def _clean(value: object) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _is_baidu_redirect(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return (
        (host == "baidu.com" or host.endswith(".baidu.com"))
        and parts.path.startswith("/link")
    )


class BaiduCrawlProvider:
    """解析百度 HTML，并将百度站内跳转还原为原网页 URL。"""

    def __init__(
        self,
        *,
        base_url: str = "https://www.baidu.com/s",
        timeout: float | None = None,
        client: httpx.Client | None = None,
        user_agent: str | None = None,
        resolve_delay: float | None = None,
        max_redirects: int = 3,
    ) -> None:
        self.base_url = base_url
        self.timeout = (
            timeout if timeout is not None else settings.search_timeout_seconds
        )
        self._client = client
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self.resolve_delay = (
            max(0.0, settings.search_fetch_delay_seconds)
            if resolve_delay is None
            else max(0.0, resolve_delay)
        )
        self.max_redirects = max(1, max_redirects)

    @property
    def is_configured(self) -> bool:
        return True

    @property
    def headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }

    def build_params(
        self, query: str, *, engine: str = "baidu", limit: int = 10
    ) -> dict[str, Any]:
        if engine.strip().lower() not in SUPPORTED_ENGINES:
            raise SearchError(f"百度爬虫仅支持引擎：baidu；收到：{engine}")
        # 不传 rn：非标准取值可能让百度只返回百科/聚合卡片。
        # 结果数量由解析层按 limit 截取。
        return {"wd": query.strip()}

    def search(
        self, query: str, *, engine: str = "baidu", limit: int = 10
    ) -> list[SearchResult]:
        query = query.strip()
        if not query:
            return []
        params = self.build_params(query, engine=engine, limit=limit)
        owns_client = self._client is None
        client = self._client or httpx.Client(
            timeout=self.timeout, follow_redirects=True
        )
        try:
            response = client.get(
                self.base_url, params=params, headers=self.headers
            )
            if response.status_code >= 400:
                raise SearchError(f"百度搜索返回 HTTP {response.status_code}")

            soup = BeautifulSoup(response.text, "lxml")
            blocks = soup.select("div.result")
            page_title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
            page_text = _clean(soup.get_text(" ", strip=True))[:2000]
            if not blocks:
                challenge_text = f"{page_title} {page_text}"
                if any(
                    marker in challenge_text
                    for marker in ("安全验证", "验证码", "访问受限", "访问异常")
                ) or "captcha" in challenge_text.lower():
                    raise SearchError(
                        "百度搜索触发安全验证或访问限制，请降低频率并稍后再试"
                    )
            return self.parse_html(response.text, limit=limit, client=client)
        except httpx.HTTPError as exc:
            raise SearchError(f"百度搜索请求失败：{exc}") from exc
        finally:
            if owns_client:
                client.close()

    def _resolve_redirect(self, client: httpx.Client, url: str) -> str:
        """只跟随百度 ``/link`` 跳转，不下载最终文章正文。"""
        current = url
        for index in range(self.max_redirects):
            if self.resolve_delay:
                time.sleep(self.resolve_delay)
            response = client.get(
                current, headers=self.headers, follow_redirects=False
            )
            if (
                response.status_code not in _REDIRECT_STATUSES
                or not response.headers.get("location")
            ):
                return ""
            current = urljoin(current, response.headers["location"])
            if not _is_baidu_redirect(current):
                return current if is_safe_public_url(current) else ""
            if index + 1 >= self.max_redirects:
                break
        return ""

    def _resolve_url(self, client: httpx.Client | None, url: str) -> str:
        if not _is_baidu_redirect(url):
            return url if is_safe_public_url(url) else ""
        if client is None:
            return ""
        try:
            return self._resolve_redirect(client, url)
        except httpx.HTTPError as exc:
            logger.info("百度结果链接解析失败 %s：%s", url, exc)
            return ""

    @staticmethod
    def _snippet(block) -> str:
        for selector in (
            "[class*='summary-text']",
            ".c-abstract",
            ".res-desc",
            "[class*='content-right']",
        ):
            node = block.select_one(selector)
            text = _clean(node.get_text(" ", strip=True)) if node else ""
            if text:
                return text

        fragment = BeautifulSoup(str(block), "lxml")
        for node in fragment.select(
            "h3, .cosc-source, [class*='source-container'], "
            "[class*='title-wrapper'], .tts, script, style"
        ):
            node.decompose()
        return _clean(fragment.get_text(" ", strip=True))

    @staticmethod
    def _source(block, host: str) -> str:
        for selector in (".cosc-source-text", ".cosc-source"):
            node = block.select_one(selector)
            text = _clean(node.get_text(" ", strip=True)) if node else ""
            if text:
                return text
        return host

    @staticmethod
    def _published_hint(block) -> str | None:
        for selector in ("[class*='prefix-time']", "time"):
            node = block.select_one(selector)
            text = _clean(node.get_text(" ", strip=True)) if node else ""
            if text:
                return text
        return None

    def parse_html(
        self,
        html: str,
        *,
        limit: int = 10,
        client: httpx.Client | None = None,
    ) -> list[SearchResult]:
        soup = BeautifulSoup(html, "lxml")
        safe_limit = max(1, min(int(limit), 50))
        results: list[SearchResult] = []
        seen: set[str] = set()

        for block in soup.select("div.result"):
            if len(results) >= safe_limit:
                break
            anchor = block.select_one("h3 a")
            if anchor is None:
                continue
            raw_url = _clean(anchor.get("href"))
            if not raw_url:
                continue
            if raw_url.startswith("//"):
                raw_url = f"https:{raw_url}"
            raw_url = urljoin("https://www.baidu.com/", raw_url)
            if not raw_url.startswith(("http://", "https://")):
                continue

            url = self._resolve_url(client, raw_url)
            if not url:
                continue
            dedupe_key = url.split("#", 1)[0].rstrip("/")
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            host = (urlsplit(url).hostname or "").lower()
            title = _clean(anchor.get_text("", strip=True)) or url
            results.append(
                SearchResult(
                    title=title[:300],
                    url=url,
                    snippet=self._snippet(block)[:500],
                    engine="baidu",
                    rank=len(results) + 1,
                    source=self._source(block, host),
                    published_hint=self._published_hint(block),
                )
            )
        return results
