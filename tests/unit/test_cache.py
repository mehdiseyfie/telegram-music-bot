"""RedisBackend against a minimal stand-in for the redis client."""

from __future__ import annotations

import fnmatch
from collections.abc import AsyncIterator

from app.core.cache import SCAN_BATCH, CacheBackend, RedisBackend
from tests.fakes import MockCacheBackend


class FakeRedis:
    def __init__(self, keys: list[str]) -> None:
        self.keys = set(keys)
        self.delete_calls: list[tuple[str, ...]] = []

    async def scan_iter(self, match: str, count: int) -> AsyncIterator[str]:
        for key in sorted(self.keys):
            if fnmatch.fnmatchcase(key, match):
                yield key

    async def delete(self, *names: str) -> int:
        self.delete_calls.append(names)
        present = self.keys & set(names)
        self.keys -= present
        return len(present)


async def test_clear_namespace_deletes_only_that_namespace_in_batches() -> None:
    keys = [f"search:{i}" for i in range(SCAN_BATCH + 3)] + ["user:1", "searching:1"]
    redis = FakeRedis(keys)

    deleted = await RedisBackend(redis).clear(namespace="search")  # type: ignore[arg-type]

    assert deleted == SCAN_BATCH + 3
    assert redis.keys == {"user:1", "searching:1"}
    assert [len(call) for call in redis.delete_calls] == [SCAN_BATCH, 3]


async def test_clear_single_key() -> None:
    redis = FakeRedis(["a", "b"])

    assert await RedisBackend(redis).clear(key="a") == 1  # type: ignore[arg-type]
    assert redis.keys == {"b"}


async def test_clear_without_arguments_deletes_nothing() -> None:
    redis = FakeRedis(["a"])

    assert await RedisBackend(redis).clear() == 0  # type: ignore[arg-type]
    assert redis.keys == {"a"}


def test_both_backends_satisfy_the_protocol() -> None:
    assert isinstance(RedisBackend(FakeRedis([])), CacheBackend)  # type: ignore[arg-type]
    assert isinstance(MockCacheBackend(), CacheBackend)
