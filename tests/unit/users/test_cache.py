"""The user cache helpers degrade to "miss" instead of failing the update."""

from __future__ import annotations

import uuid

import pytest

from app.core.database.base import UserId
from app.i18n import Language
from app.users.cache import (
    USER_CACHE_TTL,
    UserContext,
    cache_user,
    forget_user,
    get_cached_user,
    user_cache_key,
)
from tests.fakes import MockCacheBackend

ALICE = UserContext(id=UserId(uuid.uuid4()), telegram_id=42, language=Language.FA)


class BrokenCache(MockCacheBackend):
    async def get(self, key: str) -> str | None:
        raise ConnectionError("redis down")

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        raise ConnectionError("redis down")

    async def delete(self, key: str) -> bool:
        raise ConnectionError("redis down")


def test_context_round_trips_through_json() -> None:
    assert UserContext.loads(ALICE.dumps()) == ALICE


async def test_cached_user_is_read_back_with_a_ttl() -> None:
    cache = MockCacheBackend()

    await cache_user(cache, ALICE)

    assert await get_cached_user(cache, 42) == ALICE
    assert cache.ttls[user_cache_key(42)] == USER_CACHE_TTL


async def test_forget_removes_the_entry() -> None:
    cache = MockCacheBackend()
    await cache_user(cache, ALICE)

    await forget_user(cache, 42)

    assert await get_cached_user(cache, 42) is None


@pytest.mark.parametrize("raw", ["not json", '{"id": "x"}', '{"id": "1", "telegram_id": 1}'])
async def test_unreadable_entry_is_a_miss(raw: str) -> None:
    cache = MockCacheBackend()
    await cache.set(user_cache_key(42), raw)

    assert await get_cached_user(cache, 42) is None


async def test_a_broken_cache_is_a_miss_not_an_error() -> None:
    cache = BrokenCache()

    assert await get_cached_user(cache, 42) is None
    await cache_user(cache, ALICE)
    await forget_user(cache, 42)
