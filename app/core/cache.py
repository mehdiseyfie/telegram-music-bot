"""The cache, behind one interface.

Nothing in the app talks to a cache client directly: everything depends on the
`CacheBackend` protocol and gets the one instance created at startup through
the dispatcher (`dp["cache"]`), wrapped around the one redis client from
`create_redis()`. That is what lets the backend be a
configuration choice, and what lets the test suite put an in-process fake in
the same slot.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Final, Protocol, cast, runtime_checkable

from redis.asyncio.client import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

# What `read_json` returns for a key with nothing usable under it. Not `None`:
# a cached `null` is a real answer ("Deezer has no such track").
MISSING: Final = object()

# How many keys `clear(namespace=...)` asks redis for per SCAN round trip.
SCAN_BATCH = 500


@runtime_checkable
class CacheBackend(Protocol):
    """What the rest of the app is allowed to assume about the cache."""

    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, expire: int | None = None) -> bool: ...

    async def delete(self, key: str) -> bool: ...

    async def clear(self, namespace: str | None = None, key: str | None = None) -> int: ...

    async def close(self) -> None: ...


class RedisBackend:
    """The client is created with `decode_responses=True`, so every value that
    comes back is `str`. redis-py's annotations still say `str | bytes`, hence
    the casts -- they are documenting a guarantee, not papering over one."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def get(self, key: str) -> str | None:
        return cast("str | None", await self.redis.get(key))

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        return bool(await self.redis.set(key, value, ex=expire))

    async def delete(self, key: str) -> bool:
        return bool(await self.redis.delete(key) == 1)

    async def clear(self, namespace: str | None = None, key: str | None = None) -> int:
        """Delete one key, or every key under `namespace:`.

        SCAN rather than KEYS: KEYS walks the whole keyspace in one blocking
        call, which stalls every other client of the server while it runs.
        Namespaces are code constants; they must not contain glob characters.
        """
        if namespace:
            deleted = 0
            batch: list[str] = []
            async for name in self.redis.scan_iter(match=f"{namespace}:*", count=SCAN_BATCH):
                batch.append(name)
                if len(batch) >= SCAN_BATCH:
                    deleted += await self.redis.delete(*batch)
                    batch.clear()
            if batch:
                deleted += await self.redis.delete(*batch)
            return deleted
        if key:
            return int(await self.redis.delete(key))
        return 0

    async def close(self) -> None:
        await self.redis.aclose()


async def create_redis() -> Redis:
    """The process-wide redis client, shared by the cache and the rate limiter.
    Call once, at startup; fails fast if redis is unreachable."""
    client = Redis(
        host=settings.CACHE_HOST,
        port=settings.CACHE_PORT,
        password=settings.CACHE_PASSWORD or None,
        db=settings.CACHE_DB,
        socket_timeout=settings.CACHE_TIMEOUT,
        socket_connect_timeout=settings.CACHE_TIMEOUT,
        decode_responses=True,
    )
    await client.ping()
    return client


async def read_json(cache: CacheBackend, key: str) -> Any:
    """The JSON value cached under `key`, or `MISSING`. A cache that is down or
    holds junk is a miss: callers fall back to the source, never fail."""
    try:
        raw = await cache.get(key)
    except Exception:
        logger.warning("cache read failed for %s", key, exc_info=True)
        return MISSING
    if raw is None:
        return MISSING
    try:
        return json.loads(raw)
    except ValueError:
        logger.warning("discarding an unreadable cache entry %s", key)
        return MISSING


async def write_json(cache: CacheBackend, key: str, value: Any, *, expire: int) -> None:
    """Cache `value` (anything `json.dumps` takes, `None` included) for `expire` seconds."""
    try:
        await cache.set(key, json.dumps(value, separators=(",", ":")), expire=expire)
    except Exception:
        logger.warning("cache write failed for %s", key, exc_info=True)
