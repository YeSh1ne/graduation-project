"""API 级限流（进程内滑动窗口）。

用于在进入检索/模型/工具调用前拦截高频请求，统一返回 HTTP 429 / code 42901
并携带 ``Retry-After`` 响应头。当前为单进程内存实现，重启清零、多实例不共享；
后续可替换为 Redis Lua 令牌桶而保持本模块接口不变。
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass

from app.core.config import settings
from app.core.errors import AppError
from app.db.models import User


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after: int = 0
    remaining: int = 0


class InMemorySlidingWindowLimiter:
    """每个 key 保存窗口内成功请求时间戳，线程安全。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = {}
        self._last_prune = time.monotonic()

    def check(self, key: str, limit: int, window_seconds: int) -> RateLimitDecision:
        limit = int(limit)
        window_seconds = int(window_seconds)
        if limit <= 0 or window_seconds <= 0:
            return RateLimitDecision(True, 0, 0)
        now = time.monotonic()
        with self._lock:
            self._prune_idle(now, window_seconds)
            events = self._events.get(key)
            if events is None:
                events = deque()
                self._events[key] = events
            cutoff = now - window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, math.ceil(events[0] + window_seconds - now))
                return RateLimitDecision(False, retry_after, 0)
            events.append(now)
            return RateLimitDecision(True, 0, max(0, limit - len(events)))

    def _prune_idle(self, now: float, window_seconds: int) -> None:
        if now - self._last_prune < max(30, window_seconds):
            return
        self._last_prune = now
        cutoff = now - window_seconds
        stale = [key for key, events in self._events.items() if not events or events[-1] <= cutoff]
        for key in stale:
            self._events.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._last_prune = time.monotonic()


limiter = InMemorySlidingWindowLimiter()


def enforce_api_rate_limit(user: User, bucket: str = "llm") -> RateLimitDecision:
    """校验当前用户在某类接口桶内的频率；超限抛出 429 / 42901。"""
    if not settings.api_rate_limit_enabled:
        return RateLimitDecision(True, 0, 0)
    limit = int(settings.api_rate_limit_per_minute)
    window_seconds = int(settings.api_rate_limit_window_seconds)
    decision = limiter.check(f"{bucket}:{user.id}", limit, window_seconds)
    if not decision.allowed:
        raise AppError(
            429,
            42901,
            "请求过于频繁，请稍后重试",
            {
                "bucket": bucket,
                "limit": limit,
                "window_seconds": window_seconds,
                "retry_after": decision.retry_after,
            },
            headers={"Retry-After": str(decision.retry_after)},
        )
    return decision


def reset_api_rate_limits() -> None:
    limiter.reset()