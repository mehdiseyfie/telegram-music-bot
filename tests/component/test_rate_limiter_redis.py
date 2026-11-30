"""RedisRateLimiter against a real redis (TEST_REDIS_URL): the Lua script is
the part no fake can vouch for. Each test uses its own key prefix."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.core.config import settings
from app.core.ratelimit import RedisRateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1_700_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest_asyncio.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(settings.TEST_REDIS_URL, decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest_asyncio.fixture
async def limiter(redis: Redis, clock: Clock) -> AsyncIterator[RedisRateLimiter]:
    yield RedisRateLimiter(redis, clock=clock)


@pytest_asyncio.fixture
async def key(redis: Redis) -> AsyncIterator[str]:
    prefix = f"test:{uuid.uuid4().hex}"
    yield f"{prefix}:hits"
    await redis.delete(f"{prefix}:hits", f"{prefix}:warned")


async def test_exactly_the_limit_is_allowed(limiter: RedisRateLimiter, key: str) -> None:
    decisions = [await limiter.hit(key, limit=3, window_seconds=60) for _ in range(4)]

    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[-1].retry_after == 60


async def test_requests_in_the_same_millisecond_count_separately(
    limiter: RedisRateLimiter, key: str, redis: Redis
) -> None:
    """The legacy limiter used the second as the member, so a burst counted once."""
    for _ in range(3):
        await limiter.hit(key, limit=10, window_seconds=60)

    assert await redis.zcard(key) == 3


async def test_blocked_requests_do_not_extend_the_block(
    limiter: RedisRateLimiter, key: str, clock: Clock
) -> None:
    await limiter.hit(key, limit=2, window_seconds=60)
    await limiter.hit(key, limit=2, window_seconds=60)
    clock.now += 30
    blocked = await limiter.hit(key, limit=2, window_seconds=60)
    clock.now += 30.001  # the first two leave the window

    assert (blocked.allowed, blocked.retry_after) == (False, 30)
    assert (await limiter.hit(key, limit=2, window_seconds=60)).allowed


async def test_keys_expire_with_the_window(
    limiter: RedisRateLimiter, key: str, redis: Redis
) -> None:
    await limiter.hit(key, limit=2, window_seconds=60)

    assert 0 < await redis.pttl(key) <= 60_000


async def test_the_first_warning_is_given_once_per_cooldown(
    limiter: RedisRateLimiter, key: str, redis: Redis
) -> None:
    warned = key.replace(":hits", ":warned")

    assert await limiter.first_warning(warned, cooldown_seconds=30) is True
    assert await limiter.first_warning(warned, cooldown_seconds=30) is False
    assert 0 < await redis.ttl(warned) <= 30
