"""Keeps answers to general questions in Redis, shared between chats.

Only a hash of the question and the answer are stored. Without Redis, everything still works.
"""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from typing import Literal, get_args

from loguru import logger
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from bachataa_agent.config import AgentConfig

# How a message was treated: "skipped" are those that must not be answered from the cache.
type CacheResult = Literal["hit", "miss", "skipped", "unavailable"]
CACHE_RESULTS: frozenset[CacheResult] = frozenset(get_args(CacheResult.__value__))

KEY_PREFIX = "bachataa:answer:"
# It runs on this computer. Waiting longer would delay every reply when it hangs.
TIMEOUT = 0.5


class AnswerCache:
    def __init__(self, redis: Redis, ttl: int, prefix: str = KEY_PREFIX) -> None:
        self._redis = redis
        self._ttl = ttl
        self._prefix = prefix

    async def available(self) -> bool:
        return bool(await self._run(self._redis.ping()))

    async def get(self, identity: object) -> str | None:
        return await self._run(self._redis.get(self._key(identity)))

    async def set(self, identity: object, answer: str) -> None:
        await self._run(self._redis.set(self._key(identity), answer, ex=self._ttl))

    async def count(self) -> int | None:
        """Return how many answers are stored, or None if Redis cannot be reached."""

        async def scan() -> int:
            return sum([1 async for _ in self._redis.scan_iter(f"{self._prefix}*", count=1000)])

        return await self._run(scan())

    def _key(self, identity: object) -> str:
        return self._prefix + hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    async def _run[T](self, command: Awaitable[T]) -> T | None:
        try:
            async with asyncio.timeout(TIMEOUT):
                return await command
        except (RedisError, OSError, TimeoutError) as error:
            logger.warning("The answer cache is not available: {}", type(error).__name__)
            return None


@asynccontextmanager
async def open_answer_cache(config: AgentConfig) -> AsyncIterator[AnswerCache | None]:
    if config.redis_url is None:
        yield None
        return
    redis = Redis.from_url(
        str(config.redis_url),
        decode_responses=True,
        socket_connect_timeout=TIMEOUT,
        socket_timeout=TIMEOUT,
        retry=Retry(NoBackoff(), 0),
    )
    try:
        yield AnswerCache(redis, config.cache_ttl)
    finally:
        await redis.aclose()
