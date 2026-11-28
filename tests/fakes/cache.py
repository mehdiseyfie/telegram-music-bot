"""An in-process stand-in for the cache.

Satisfies the `CacheBackend` protocol with a dict underneath. TTLs are recorded
but not enforced -- a test that needs expiry to happen should say so explicitly
by deleting the key, not sleep.
"""

from __future__ import annotations


class MockCacheBackend:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        self.store[key] = value
        if expire is not None:
            self.ttls[key] = expire
        return True

    async def delete(self, key: str) -> bool:
        self.ttls.pop(key, None)
        return self.store.pop(key, None) is not None

    async def clear(self, namespace: str | None = None, key: str | None = None) -> int:
        if namespace:
            keys = [k for k in self.store if k.startswith(f"{namespace}:")]
            for k in keys:
                await self.delete(k)
            return len(keys)
        if key:
            return int(await self.delete(key))
        return 0

    async def close(self) -> None:
        return None
