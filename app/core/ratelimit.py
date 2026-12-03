"""Per-user rate limiting: a sliding window kept in redis.

Each user has a sorted set of their recent requests, scored by time. One Lua
script drops what fell out of the window, counts what is left, and records
the new request only if it is allowed -- atomically, so concurrent updates
cannot both slip under the limit. That fixes the legacy limiter's three bugs
(docs/REVIEW.md #6 and its finding): requests in the same second no longer merge
into one member, `limit` really means `limit` (not `limit + 1`), and blocked
requests are not recorded, so a user who keeps tapping is let back in once
the window has moved on.

Like the cache, it sits behind a protocol: the middleware never sees redis,
and the tests use `tests/fakes/ratelimit.FakeRateLimiter`.
"""

from __future__ import annotations

import math
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from redis.asyncio.client import Redis


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    retry_after: int = 0  # whole seconds until the next request would be allowed


@runtime_checkable
class RateLimiter(Protocol):
    async def hit(self, key: str, *, limit: int, window_seconds: int) -> Decision:
        """Count one request against `key`, unless that would exceed `limit`."""
        ...

    async def first_warning(self, key: str, *, cooldown_seconds: int) -> bool:
        """True the first time per cooldown, so a user is told once, not per tap."""
        ...


_SLIDING_WINDOW = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
if redis.call('ZCARD', key) < limit then
    redis.call('ZADD', key, now, ARGV[4])
    redis.call('PEXPIRE', key, window)
    return 0
end
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
return tonumber(oldest[2]) + window - now
"""


class RedisRateLimiter:
    def __init__(self, redis: Redis, *, clock: Callable[[], float] = time.time) -> None:
        self._redis = redis
        self._script = redis.register_script(_SLIDING_WINDOW)
        self._clock = clock

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> Decision:
        now_ms = int(self._clock() * 1000)
        wait_ms = int(
            await self._script(
                keys=[key],
                # A unique member per request: two in the same millisecond still count twice.
                args=[now_ms, window_seconds * 1000, limit, f"{now_ms}:{uuid.uuid4().hex}"],
            )
        )
        if wait_ms <= 0:
            return Decision(allowed=True)
        return Decision(allowed=False, retry_after=max(1, math.ceil(wait_ms / 1000)))

    async def first_warning(self, key: str, *, cooldown_seconds: int) -> bool:
        return bool(await self._redis.set(key, "1", nx=True, ex=max(1, cooldown_seconds)))
