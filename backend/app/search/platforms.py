"""电商平台适配层：平台选择、域名限定检索与商品 URL 过滤。

当前版本不调用各平台的私有接口。商品类查询先由平台选择器选中平台，
再通过通用搜索服务按 ``site:<domain>`` 限定站点，最后只保留商品详情页
URL。官方开放平台接口需要的授权和配额不同，后续作为单独适配器接入。
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Sequence
from urllib.parse import urlsplit

from app.core.config import settings
from app.search.base import (
    SearchError,
    SearchNotConfigured,
    SearchProvider,
    SearchResult,
)
from app.search.service import result_dedupe_key, search_web

logger = logging.getLogger(__name__)


def _compile_patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)


@dataclass(frozen=True, slots=True)
class PlatformProfile:
    """一个平台的域名、别名和商品详情页 URL 规则。"""

    key: str
    label: str
    domains: tuple[str, ...]
    site_domains: tuple[str, ...]
    aliases: tuple[str, ...]
    product_url_patterns: tuple[re.Pattern[str], ...]
    excluded_host_prefixes: tuple[str, ...] = ()

    def matches_domain(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        if not host:
            return False
        if not any(
            host == domain or host.endswith(f".{domain}")
            for domain in self.domains
        ):
            return False
        return not any(
            host.startswith(prefix) for prefix in self.excluded_host_prefixes
        )

    def is_product_url(self, url: str) -> bool:
        return any(pattern.search(url) for pattern in self.product_url_patterns)

    def accepts_url(self, url: str) -> bool:
        return self.matches_domain(url) and self.is_product_url(url)


PLATFORM_PROFILES: tuple[PlatformProfile, ...] = (
    PlatformProfile(
        key="jd",
        label="京东",
        domains=("jd.com",),
        site_domains=("jd.com",),
        aliases=("京东", "京东商城", "jingdong", "jd.com", "jd"),
        product_url_patterns=_compile_patterns(
            r"https?://item\.(?:m\.)?jd\.com/(?:\d+\.html|product/\d+\.html)",
        ),
        excluded_host_prefixes=("club.", "review.", "search."),
    ),
    PlatformProfile(
        key="taobao",
        label="淘宝/天猫",
        domains=("taobao.com", "tmall.com"),
        site_domains=("taobao.com", "tmall.com"),
        aliases=("淘宝", "淘宝网", "taobao", "天猫", "tmall"),
        product_url_patterns=_compile_patterns(
            r"https?://(?:www\.)?taobao\.com/(?:item\.htm|list/item/|item/)",
            r"https?://(?:detail|detail\.m)\.tmall\.com/item\.htm",
            r"https?://(?:h5\.m\.taobao\.com|m\.taobao\.com)/awp/core/detail\.htm",
        ),
        excluded_host_prefixes=("bk.", "login.", "passport."),
    ),
    PlatformProfile(
        key="pdd",
        label="拼多多",
        domains=("pinduoduo.com", "yangkeduo.com"),
        site_domains=("yangkeduo.com",),
        aliases=("拼多多", "pdd", "pinduoduo", "yangkeduo"),
        product_url_patterns=_compile_patterns(
            r"https?://(?:mobile\.)?yangkeduo\.com/goods(?:\.html|/)",
        ),
        excluded_host_prefixes=("lp.", "m.pinduoduo."),
    ),
)

_PLATFORM_BY_KEY = {profile.key: profile for profile in PLATFORM_PROFILES}


@dataclass(slots=True)
class EcommerceSearchOutcome:
    results: list[SearchResult] = field(default_factory=list)
    platforms: tuple[str, ...] = ()
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _parse_platform_csv(raw: str) -> tuple[str, ...]:
    keys: list[str] = []
    for part in raw.split(","):
        key = part.strip().lower()
        if key and key not in keys:
            keys.append(key)
    return tuple(keys)


def enabled_platforms() -> tuple[PlatformProfile, ...]:
    if not settings.ecommerce_enabled:
        return ()
    raw = (settings.ecommerce_platforms or "").strip().lower()
    if not raw:
        return ()
    keys = tuple(_PLATFORM_BY_KEY) if raw == "all" else _parse_platform_csv(raw)
    profiles: list[PlatformProfile] = []
    for key in keys:
        profile = _PLATFORM_BY_KEY.get(key)
        if profile is not None and profile not in profiles:
            profiles.append(profile)
    return tuple(profiles)


def _mentions_alias(normalized: str, alias: str) -> bool:
    if alias.isascii():
        return bool(
            re.search(
                rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])",
                normalized,
            )
        )
    return alias in normalized


def select_platforms(text: str) -> tuple[str, ...]:
    """按文本中提到的平台选择；没有提到时使用所有启用平台。"""
    profiles = enabled_platforms()
    if not profiles:
        return ()
    normalized = text.casefold()
    mentioned = tuple(
        profile.key
        for profile in profiles
        if any(_mentions_alias(normalized, alias) for alias in profile.aliases)
    )
    if mentioned:
        return mentioned
    return tuple(profile.key for profile in profiles)


def _strip_platform_mentions(text: str) -> str:
    """去掉查询里的平台名称，避免与 ``site:`` 限定叠加后过度收窄。"""
    aliases = sorted(
        {
            alias
            for profile in PLATFORM_PROFILES
            for alias in profile.aliases
        },
        key=len,
        reverse=True,
    )
    pattern = "(?:" + "|".join(re.escape(alias) for alias in aliases) + ")"
    stripped = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    return " ".join(stripped.split())


def _resolve_platforms(
    platforms: Sequence[str] | str | None,
    query: str,
) -> tuple[PlatformProfile, ...]:
    if not settings.ecommerce_enabled:
        return ()
    if platforms is None:
        keys = select_platforms(query)
    elif isinstance(platforms, str):
        keys = _parse_platform_csv(platforms)
    else:
        keys = tuple(
            dict.fromkeys(
                str(key).strip().lower()
                for key in platforms
                if str(key).strip()
            )
        )
    profiles: list[PlatformProfile] = []
    for key in keys:
        profile = _PLATFORM_BY_KEY.get(key)
        if profile is not None and profile not in profiles:
            profiles.append(profile)
    return tuple(profiles)


def search_ecommerce_platforms(
    query: str,
    *,
    platforms: Sequence[str] | str | None = None,
    engines: Sequence[str] | str | None = None,
    per_platform: int | None = None,
    max_results: int | None = None,
    provider: SearchProvider | Any | None = None,
) -> EcommerceSearchOutcome:
    """按平台限定站点做公开搜索，只保留商品详情页 URL。"""
    question = " ".join(query.split()).strip()
    search_question = _strip_platform_mentions(question) or question
    outcome = EcommerceSearchOutcome()
    if not question:
        return outcome

    profiles = _resolve_platforms(platforms, question)
    outcome.platforms = tuple(profile.key for profile in profiles)
    if not profiles:
        return outcome

    platform_limit = max(1, per_platform or settings.ecommerce_results_per_platform)
    global_limit = max(1, max_results or settings.ecommerce_max_results)
    request_limit = min(
        10,
        max(platform_limit * 2, settings.search_results_per_engine),
    )
    seen: set[str] = set()
    buckets: list[list[SearchResult]] = []
    query_count = 0

    for profile in profiles:
        accepted: list[SearchResult] = []
        site_logs: list[dict[str, Any]] = []
        platform_errors: list[str] = []
        raw_total = 0

        for domain in profile.site_domains:
            if len(accepted) >= platform_limit:
                break
            if query_count and settings.ecommerce_query_delay_seconds > 0:
                time.sleep(settings.ecommerce_query_delay_seconds)
            site_query = f"{search_question} site:{domain}"
            query_count += 1
            try:
                rows = search_web(
                    site_query,
                    category="product_price",
                    engines=engines,
                    per_engine=request_limit,
                    max_results=request_limit,
                    provider=provider,
                )
            except SearchNotConfigured:
                raise
            except SearchError as exc:
                message = f"{profile.label}（site:{domain}）搜索失败：{exc}"
                platform_errors.append(message)
                outcome.errors.append(message)
                logger.warning("%s", message)
                site_logs.append(
                    {
                        "domain": domain,
                        "query": site_query,
                        "status": "error",
                        "error": str(exc),
                    }
                )
                continue

            raw_total += len(rows)
            accepted_here = 0
            for item in rows:
                if not profile.accepts_url(item.url):
                    continue
                key = result_dedupe_key(item.url)
                if not key or key in seen:
                    continue
                seen.add(key)
                item.platform = profile.key
                accepted.append(item)
                accepted_here += 1
                if len(accepted) >= platform_limit:
                    break
            site_logs.append(
                {
                    "domain": domain,
                    "query": site_query,
                    "status": "ok",
                    "raw_results": len(rows),
                    "accepted": accepted_here,
                }
            )

        if accepted:
            status = "partial" if platform_errors else "ok"
        elif platform_errors:
            status = "error"
        else:
            status = "empty"
        outcome.tool_calls.append(
            {
                "tool": "ecommerce_search",
                "platform": profile.key,
                "label": profile.label,
                "query": question,
                "site_queries": site_logs,
                "status": status,
                "raw_results": raw_total,
                "results": len(accepted),
            }
        )
        buckets.append(accepted)

    combined: list[SearchResult] = []
    longest = max((len(bucket) for bucket in buckets), default=0)
    for rank in range(longest):
        for bucket in buckets:
            if rank >= len(bucket):
                continue
            combined.append(bucket[rank])
            if len(combined) >= global_limit:
                outcome.results = combined
                return outcome
    outcome.results = combined
    return outcome


__all__ = [
    "EcommerceSearchOutcome",
    "PLATFORM_PROFILES",
    "PlatformProfile",
    "enabled_platforms",
    "search_ecommerce_platforms",
    "select_platforms",
]
