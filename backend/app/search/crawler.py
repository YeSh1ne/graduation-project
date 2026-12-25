"""搜索结果的公开网页抓取与正文抽取。

只抓取公开、可安全访问的 HTTP(S) 页面；默认遵守 robots.txt；不绕过
登录、验证码或平台授权。抽取逻辑使用通用启发式，不依赖任何固定站点。
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.core.paths import resolve_project_path
from app.rag.text import clean_text

logger = logging.getLogger(__name__)

_ROBOTS_CACHE: dict[str, RobotFileParser | None] = {}

_CONTENT_SELECTORS = (
    "article",
    "main",
    "[role='main']",
    ".article-content",
    ".article",
    ".post-content",
    ".entry-content",
    ".news-content",
    ".detail-content",
    ".rich_media_content",
    "#article",
    "#content",
    "#main",
)

_PUBLISHED_META_KEYS = (
    "article:published_time",
    "og:published_time",
    "published_time",
    "publishdate",
    "pubdate",
    "date",
    "DC.date.issued",
    "dcterms.created",
)

_NOISE_TAGS = (
    "script",
    "style",
    "noscript",
    "svg",
    "canvas",
    "iframe",
    "form",
    "button",
    "select",
    "input",
    "textarea",
    "nav",
    "footer",
    "header",
    "aside",
)

_CN_DATETIME_RE = re.compile(
    r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\s*(\d{1,2}):(\d{2}))?"
)
_CHARSET_RE = re.compile(r"charset\s*=\s*[\"']?([A-Za-z0-9_-]+)", re.I)
_JSON_LD_DATE_RE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"', re.I)
_URL_DATE_RES = (
    re.compile(r"/(20\d{2})/(\d{1,2})/(\d{1,2})(?:/|$)"),
    re.compile(r"/(20\d{2})-(\d{1,2})-(\d{1,2})(?:/|$)"),
    re.compile(r"/(20\d{2})(\d{2})(\d{2})(?:/|$)"),
)


@dataclass(slots=True)
class FetchedPage:
    url: str
    title: str
    content: str
    source: str
    publish_time: datetime | None
    raw_html: str = ""


def clear_robots_cache() -> None:
    _ROBOTS_CACHE.clear()


def _clean_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u3000", " ")).strip()


def _is_safe_public_url(url: str) -> bool:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return False
    host = parts.hostname.rstrip(".").lower()
    if (
        host in {"localhost"}
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
    ):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return bool(address.is_global)


def is_safe_public_url(url: str) -> bool:
    """公开可访问的 HTTP(S) 地址检查（供浏览器回退等模块复用）。"""
    return _is_safe_public_url(url)


def _meta_content(soup: BeautifulSoup, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        for attr in ("property", "name", "itemprop"):
            for tag in soup.find_all("meta", attrs={attr: key}):
                value = tag.get("content")
                if value and str(value).strip():
                    return _clean_inline(str(value))
    return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(
            text.replace("Z", "+00:00").replace("z", "+00:00")
        )
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    match = _CN_DATETIME_RE.search(text)
    if match:
        year, month, day, hour, minute = match.groups()
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
        )
    return None


def _extract_title(soup: BeautifulSoup, url: str) -> str:
    title = _meta_content(soup, ("og:title", "twitter:title"))
    if title:
        return title[:500]
    h1 = soup.find("h1")
    if h1:
        title = _clean_inline(h1.get_text(" ", strip=True))
        if title:
            return title[:500]
    if soup.title:
        title = _clean_inline(soup.title.get_text(" ", strip=True))
        if title:
            return title[:500]
    return urlsplit(url).hostname or "未命名网页"


def _extract_source(soup: BeautifulSoup, url: str) -> str:
    source = _meta_content(
        soup,
        ("og:site_name", "application-name", "twitter:site"),
    )
    if source:
        return source[:128]
    host = (urlsplit(url).hostname or "未知来源").lower()
    return host[4:] if host.startswith("www.") else host


def _extract_published(
    soup: BeautifulSoup, html: str, url: str | None = None
) -> datetime | None:
    meta_value = _meta_content(soup, _PUBLISHED_META_KEYS)
    parsed = _parse_datetime(meta_value)
    if parsed:
        return parsed
    for tag in soup.find_all("time"):
        parsed = _parse_datetime(
            str(tag.get("datetime") or tag.get_text(" ", strip=True))
        )
        if parsed:
            return parsed
    match = _JSON_LD_DATE_RE.search(html)
    if match:
        parsed = _parse_datetime(match.group(1))
        if parsed:
            return parsed
    # 页面没有结构化发布时间时，尝试从文章 URL 中的日期推断（按当天结束时间，
    # 避免“最近 N 天”边界上把当天文章误判过期）。
    if url:
        path = urlsplit(url).path or ""
        for pattern in _URL_DATE_RES:
            found = pattern.search(path)
            if not found:
                continue
            year, month, day = (int(item) for item in found.groups())
            try:
                return datetime(year, month, day, 23, 59, 59)
            except ValueError:
                continue
    return None


def _content_text(node) -> str:
    blocks = node.find_all(["p", "h2", "h3", "h4", "blockquote"])
    parts: list[str] = []
    for block in blocks:
        text = _clean_inline(block.get_text(" ", strip=True))
        if len(text) >= 8:
            parts.append(text)
    if parts and sum(len(part) for part in parts) >= 120:
        return clean_text("\n".join(parts))
    return clean_text(node.get_text("\n", strip=True))


def parse_html(html: str, url: str) -> FetchedPage | None:
    """从 HTML 中抽取标题、正文、来源与发布时间；不合格时返回 None。"""
    if not html or not html.strip():
        return None
    soup = BeautifulSoup(html, "lxml")
    title = _extract_title(soup, url)
    source = _extract_source(soup, url)
    publish_time = _extract_published(soup, html, url)

    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    for tag in soup.select("[aria-hidden='true']"):
        tag.decompose()

    best_text = ""
    for selector in _CONTENT_SELECTORS:
        for node in soup.select(selector):
            text = _content_text(node)
            if len(text) > len(best_text):
                best_text = text

    if len(best_text) < settings.search_fetch_min_chars and soup.body:
        body_text = _content_text(soup.body)
        if len(body_text) > len(best_text):
            best_text = body_text

    content = clean_text(best_text)
    if len(content) < settings.search_fetch_min_chars:
        return None
    content = content[: settings.search_fetch_max_content_chars]
    return FetchedPage(
        url=url,
        title=title,
        content=content,
        source=source,
        publish_time=publish_time,
        raw_html=html,
    )


def _robots_allowed(client: httpx.Client, url: str) -> bool:
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    if robots_url not in _ROBOTS_CACHE:
        parser: RobotFileParser | None = None
        try:
            response = client.get(
                robots_url,
                timeout=min(10.0, max(1.0, settings.search_fetch_timeout_seconds)),
            )
        except httpx.HTTPError as exc:
            logger.info("robots.txt 获取失败，暂按允许处理：%s (%s)", robots_url, exc)
        else:
            if response.status_code == 200:
                parser = RobotFileParser()
                parser.set_url(robots_url)
                parser.parse(response.text.splitlines())
        _ROBOTS_CACHE[robots_url] = parser

    parser = _ROBOTS_CACHE[robots_url]
    if parser is None:
        return True
    return parser.can_fetch(settings.search_fetch_user_agent, url)


def robots_allowed(url: str) -> bool:
    """按当前配置检查 URL 是否被 robots.txt 允许。"""
    if not settings.search_fetch_respect_robots:
        return True
    if not _is_safe_public_url(url):
        return False
    client = httpx.Client(
        timeout=min(10.0, max(1.0, settings.search_fetch_timeout_seconds)),
        follow_redirects=True,
        headers={
            "User-Agent": settings.search_fetch_user_agent,
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    try:
        return _robots_allowed(client, url)
    finally:
        client.close()


def _decode_html(response: httpx.Response) -> str:
    encoding = response.encoding
    if not encoding or encoding.lower() in {"iso-8859-1", "ascii"}:
        head = response.content[:4096].decode("ascii", errors="ignore")
        match = _CHARSET_RE.search(head)
        if match:
            encoding = match.group(1)
    if not encoding:
        encoding = "utf-8"
    try:
        return response.content.decode(encoding, errors="replace")
    except LookupError:
        return response.content.decode("utf-8", errors="replace")


def fetch_page(
    url: str,
    *,
    client: httpx.Client | None = None,
    respect_robots: bool | None = None,
) -> FetchedPage | None:
    """抓取并解析一个公开网页；任何不符合要求的情况都安全跳过。"""
    if not settings.search_fetch_enabled:
        return None
    if not _is_safe_public_url(url):
        logger.info("跳过非公开/不安全 URL：%s", url)
        return None

    robots_enabled = (
        settings.search_fetch_respect_robots
        if respect_robots is None
        else respect_robots
    )
    owns_client = client is None
    actual_client = client
    if actual_client is None:
        actual_client = httpx.Client(
            timeout=settings.search_fetch_timeout_seconds,
            follow_redirects=True,
            headers={
                "User-Agent": settings.search_fetch_user_agent,
                "Accept-Language": "zh-CN,zh;q=0.9",
            },
        )

    try:
        if robots_enabled and not _robots_allowed(actual_client, url):
            logger.info("robots.txt 不允许抓取：%s", url)
            return None
        response = actual_client.get(url)
        if response.status_code >= 400:
            logger.info("网页请求失败 %s：HTTP %s", url, response.status_code)
            return None

        final_url = str(response.url)
        if not _is_safe_public_url(final_url):
            logger.info("重定向到不安全 URL，跳过：%s", final_url)
            return None
        content_type = response.headers.get("content-type", "").lower()
        if content_type and not (
            "html" in content_type or "text/plain" in content_type
        ):
            logger.info("跳过非 HTML 内容：%s (%s)", final_url, content_type)
            return None
        if len(response.content) > settings.search_fetch_max_bytes:
            logger.info("网页超过大小限制，跳过：%s", final_url)
            return None

        return parse_html(_decode_html(response), final_url)
    except httpx.HTTPError as exc:
        logger.info("网页抓取失败 %s：%s", url, exc)
        return None
    finally:
        if owns_client:
            actual_client.close()


def save_snapshot(
    url: str,
    html: str,
    *,
    snapshot_dir: str | Path | None = None,
) -> Path:
    """保存原始 HTML，便于论文复现与来源审计。"""
    root = resolve_project_path(snapshot_dir or settings.search_snapshot_dir)
    day_dir = root / datetime.now().strftime("%Y%m%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    path = day_dir / f"{digest}.html"
    path.write_text(html, encoding="utf-8")
    return path
