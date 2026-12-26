"""How the answer cache and the message queue are doing, for the Cache and Queue pages of the dashboard."""

import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import aiosqlite
from bachataa_agent import CACHE_RESULTS, CacheResult, ChatAgent
from fastapi import FastAPI, Request
from loguru import logger
from pydantic import BaseModel

from bachataa_whatsapp.auth import Session
from bachataa_whatsapp.message_queue import MessageQueue

DAYS = 14


class CacheDay(BaseModel):
    day: date
    hit: int = 0
    miss: int = 0
    # Follow-ups, images and personal messages, which must not be answered from the cache.
    skipped: int = 0
    # Redis could not be reached.
    unavailable: int = 0


class CacheStatus(BaseModel):
    # Whether REDIS_URL is set.
    enabled: bool
    available: bool
    # Answers stored now, or None if unknown.
    entries: int | None
    # The last days, oldest first, also those without messages.
    days: list[CacheDay]


class QueueItem(BaseModel):
    # A phone number, or "self" for the owner's own chat.
    contact: str
    accepted_at: float
    working: bool


class QueueStatus(BaseModel):
    # Whether RABBITMQ_URL is set.
    enabled: bool
    connected: bool
    # Whether messages are taken out of the queue. Only while WhatsApp is connected.
    consuming: bool
    # How many chats are handled at the same time.
    concurrency: int
    # Messages that RabbitMQ has not handed over yet, or None if unknown.
    stored: int | None
    # Messages taken out but not finished, in the order in which they arrived.
    items: list[QueueItem]
    # Finished in the last 24 hours, and how long that took on average, with the waiting
    # between attempts but not the time in the queue.
    finished: int
    average_seconds: float | None


class SystemStatus(BaseModel):
    now: float
    cache: CacheStatus
    queue: QueueStatus


class CacheCounter:
    """Counts per day how the cache was used. Nothing about the questions is kept."""

    def __init__(self, db: aiosqlite.Connection, on_change: Callable[[], None]) -> None:
        self._db = db
        self._on_change = on_change

    async def add(self, result: CacheResult) -> None:
        try:
            await self._db.execute(
                "INSERT INTO cache_use (day, result, count) VALUES (?, ?, 1) "
                "ON CONFLICT (day, result) DO UPDATE SET count = count + 1",
                (date.today().isoformat(), result),
            )
            await self._db.commit()
        except Exception:
            # The answer matters more than the statistics.
            logger.exception("Could not count the use of the cache")
        self._on_change()

    async def days(self) -> list[CacheDay]:
        first = date.today() - timedelta(days=DAYS - 1)
        counts: dict[str, dict[str, int]] = {}
        async with self._db.execute(
            "SELECT day, result, count FROM cache_use WHERE day >= ?", (first.isoformat(),)
        ) as cursor:
            async for day, result, count in cursor:
                if result in CACHE_RESULTS:
                    counts.setdefault(day, {})[result] = count
        days = [first + timedelta(days=n) for n in range(DAYS)]
        return [CacheDay(day=day, **counts.get(day.isoformat(), {})) for day in days]


@asynccontextmanager
async def open_cache_counter(
    db_path: Path, on_change: Callable[[], None]
) -> AsyncIterator[CacheCounter]:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS cache_use (day TEXT NOT NULL, result TEXT NOT NULL, "
            "count INTEGER NOT NULL, PRIMARY KEY (day, result))"
        )
        await db.commit()
        yield CacheCounter(db, on_change)


async def _queue_status(queue: MessageQueue | None) -> QueueStatus:
    if queue is None:
        return QueueStatus(
            enabled=False,
            connected=False,
            consuming=False,
            concurrency=0,
            stored=None,
            items=[],
            finished=0,
            average_seconds=None,
        )
    finished, average = await queue.finished_since(time.time() - 24 * 3600)
    return QueueStatus(
        enabled=True,
        connected=queue.connected,
        consuming=queue.consuming,
        concurrency=queue.concurrency,
        stored=await queue.stored(),
        items=[
            QueueItem(
                contact=item.thread_id.removeprefix("whatsapp:"),
                accepted_at=item.accepted_at,
                working=item.working,
            )
            for item in queue.items()
        ],
        finished=finished,
        average_seconds=average,
    )


def add_system(app: FastAPI) -> None:
    """Add the route. Expects `agent`, `audit`, `cache_counter` and `queue` in the app's state."""

    @app.get("/api/system")
    async def get_system(request: Request) -> SystemStatus:
        session: Session = request.state.session
        await app.state.audit.record_view(session.id, session.user.name, "system.view")
        agent: ChatAgent = app.state.agent
        entries = await agent.count_cached()
        cache = CacheStatus(
            enabled=agent.has_cache,
            available=entries is not None,
            entries=entries,
            days=await app.state.cache_counter.days(),
        )
        return SystemStatus(now=time.time(), cache=cache, queue=await _queue_status(app.state.queue))
