"""单实例订阅调度器：数据库中的 next_run_at 是唯一调度依据。"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import settings
from app.core.errors import AppError
from app.db.base import utcnow
from app.services.subscriptions import (
    due_subscription_ids,
    execute_subscription,
    recover_interrupted_runs,
)

logger = logging.getLogger(__name__)
_scheduler = AsyncIOScheduler(timezone="UTC")


async def poll_due_subscriptions() -> None:
    for subscription_id in due_subscription_ids():
        try:
            await asyncio.to_thread(
                execute_subscription,
                subscription_id,
                trigger_type="SCHEDULED",
            )
        except AppError as exc:
            logger.info("订阅 %s 本次未调度：%s", subscription_id, exc.message)
        except Exception:
            logger.exception("订阅 %s 调度失败", subscription_id)


def start_scheduler() -> None:
    recover_interrupted_runs()
    if not settings.scheduler_enabled or _scheduler.running:
        return
    _scheduler.add_job(
        poll_due_subscriptions,
        trigger=IntervalTrigger(seconds=settings.scheduler_poll_seconds),
        id="subscription-due-poller",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        next_run_time=utcnow(),
    )
    _scheduler.start()


def stop_scheduler() -> None:
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
