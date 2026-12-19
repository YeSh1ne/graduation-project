"""JS 页面渲染回退抓取。

普通 HTTP 抓取拿不到正文时，用本机 Edge/Chrome 的无头浏览器渲染公开页面。
默认使用移动端上下文；只处理公开页面并遵守 robots.txt，不绕过登录、
验证码或平台频控。浏览器启动失败时静默返回 None，由上层回退到摘要。
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from app.core.config import settings
from app.search.crawler import (
    FetchedPage,
    is_safe_public_url,
    parse_html,
    robots_allowed,
)

logger = logging.getLogger(__name__)

_MOBILE_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
)
_BLOCK_TITLE_HINTS = (
    "登录",
    "验证码",
    "安全验证",
    "访问受限",
    "频控",
    "请稍后重试",
    "captcha",
    "sign in",
    "access denied",
)
_BLOCK_HOST_PREFIXES = ("login.", "passport.", "plogin.", "sso.")
_BLOCK_HOST_CONTAINS = ("frequent-pro", "captcha")
_BLOCK_PATH_MARKERS = ("/login", "/signin", "/captcha", "/verify")
_BLOCK_CONTENT_HINTS = (
    "请登录后",
    "登录后查看",
    "请输入验证码",
    "安全验证",
    "访问过于频繁",
    "暂时无法展示",
)


def _channel_candidates(channel: str | None = None) -> tuple[str | None, ...]:
    candidates: list[str | None] = []
    for candidate in (channel or settings.search_browser_channel, "msedge", "chrome"):
        value = (candidate or "").strip()
        if value and value not in candidates:
            candidates.append(value)
    candidates.append(None)
    return tuple(candidates)


def _looks_like_blocked_page(title: str, url: str, content: str) -> bool:
    """识别登录、验证码、频控等不适合作正文入库的页面。"""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = (parts.path or "").lower()
    title_lower = (title or "").casefold()

    if any(hint in title_lower for hint in _BLOCK_TITLE_HINTS):
        return True
    if host.startswith(_BLOCK_HOST_PREFIXES):
        return True
    if any(marker in host for marker in _BLOCK_HOST_CONTAINS):
        return True
    if any(marker in path for marker in _BLOCK_PATH_MARKERS):
        return True
    content_lower = (content or "").casefold()
    if len(content_lower) < 600 and any(
        hint in content_lower[:1500] for hint in _BLOCK_CONTENT_HINTS
    ):
        return True
    return False


def _block_heavy_assets(route, request) -> None:  # pragma: no cover - 浏览器回调
    if request.resource_type in {"image", "media", "font"}:
        route.abort()
    else:
        route.continue_()


def _validate_rendered(
    source_url: str,
    final_url: str,
    title: str,
    html: str,
) -> FetchedPage | None:
    if not html or not html.strip():
        logger.info("浏览器渲染结果为空：%s", final_url)
        return None
    if not is_safe_public_url(final_url):
        logger.info("浏览器重定向到不安全 URL，跳过：%s", final_url)
        return None
    if (
        final_url != source_url
        and settings.search_fetch_respect_robots
        and not robots_allowed(final_url)
    ):
        logger.info("robots.txt 不允许浏览器渲染重定向页面：%s", final_url)
        return None
    if len(html) > settings.search_fetch_max_bytes:
        logger.info("浏览器渲染页面超过大小限制，跳过：%s", final_url)
        return None
    parsed = parse_html(html, final_url)
    if parsed is None:
        logger.info("浏览器渲染后正文不足：%s", final_url)
        return None
    if _looks_like_blocked_page(title, final_url, parsed.content):
        logger.info("浏览器页面疑似登录/验证/频控页，跳过：%s (%s)", final_url, title)
        return None
    return parsed


def fetch_rendered_page(
    url: str,
    *,
    timeout_ms: int | None = None,
    wait_ms: int | None = None,
    channel: str | None = None,
    mobile: bool | None = None,
) -> FetchedPage | None:
    """用无头浏览器渲染一个公开页面；失败或不可用时返回 None。

    应在同步后台线程中调用（例如 FastAPI 的 ``asyncio.to_thread``），避免直接
    在 asyncio 事件循环线程中运行 sync Playwright。
    """
    if not settings.search_fetch_enabled or not settings.search_browser_enabled:
        return None
    if not is_safe_public_url(url):
        logger.info("浏览器跳过非公开/不安全 URL：%s", url)
        return None
    if settings.search_fetch_respect_robots and not robots_allowed(url):
        logger.info("robots.txt 不允许浏览器渲染：%s", url)
        return None

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.warning("浏览器渲染不可用：未安装 playwright")
        return None

    resolved_timeout_ms = (
        timeout_ms
        if timeout_ms is not None
        else max(1000, int(settings.search_browser_timeout_seconds * 1000))
    )
    resolved_wait_ms = (
        wait_ms if wait_ms is not None else max(0, settings.search_browser_wait_ms)
    )
    use_mobile = settings.search_browser_mobile if mobile is None else mobile

    with sync_playwright() as playwright:
        browser = None
        last_error: Exception | None = None
        for candidate in _channel_candidates(channel):
            try:
                if candidate:
                    browser = playwright.chromium.launch(
                        headless=True, channel=candidate
                    )
                else:
                    browser = playwright.chromium.launch(headless=True)
                break
            except PlaywrightError as exc:
                last_error = exc
                logger.info(
                    "无头浏览器启动失败（%s）：%s", candidate or "chromium", exc
                )
        if browser is None:
            logger.warning(
                "浏览器渲染不可用：未能启动本机 Edge/Chrome/Chromium（%s）",
                last_error,
            )
            return None

        try:
            context_kwargs: dict[str, Any] = {
                "locale": "zh-CN",
                "timezone_id": "Asia/Shanghai",
            }
            if use_mobile:
                context_kwargs.update(
                    {
                        "viewport": {"width": 412, "height": 915},
                        "is_mobile": True,
                        "has_touch": True,
                        "user_agent": _MOBILE_USER_AGENT,
                    }
                )
            else:
                context_kwargs.update({"viewport": {"width": 1366, "height": 900}})

            context = browser.new_context(**context_kwargs)
            try:
                page = context.new_page()
                page.route("**/*", _block_heavy_assets)
                page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=resolved_timeout_ms,
                )
                try:
                    page.wait_for_load_state(
                        "networkidle",
                        timeout=min(5000, max(1000, resolved_timeout_ms)),
                    )
                except PlaywrightTimeoutError:
                    pass
                if resolved_wait_ms > 0:
                    page.wait_for_timeout(resolved_wait_ms)
                final_url = page.url
                page_title = page.title()
                html = page.content()
            except PlaywrightTimeoutError:
                logger.info("无头浏览器渲染超时：%s", url)
                return None
            except PlaywrightError as exc:
                logger.info("无头浏览器渲染失败 %s：%s", url, exc)
                return None
            finally:
                context.close()
        except PlaywrightError as exc:
            logger.info("无头浏览器上下文失败 %s：%s", url, exc)
            return None
        finally:
            browser.close()

    return _validate_rendered(url, final_url, page_title, html)
