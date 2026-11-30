"""An in-memory `RateLimiter` with the same sliding-window rules as the redis one
(exactly `limit` per window, blocked requests not recorded) and a clock the
test controls. `tests/component/test_rate_limiter_redis.py` holds the redis
implementation to the same rules."""

from __future__ import annotations

import math
from collections import defaultdict

from app.core.ratelimit import Decision


class FakeRateLimiter:
    def __init__(self) -> None:
        self.now = 1_000.0
        self.hits: dict[str, list[float]] = defaultdict(list)
        self.warned_until: dict[str, float] = {}
        self.broken = False

    def advance(self, seconds: float) -> None:
        self.now += seconds

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> Decision:
        if self.broken:
            raise ConnectionError("redis down")
        recent = [t for t in self.hits[key] if t > self.now - window_seconds]
        self.hits[key] = recent
        if len(recent) < limit:
            recent.append(self.now)
            return Decision(allowed=True)
        return Decision(
            allowed=False, retry_after=max(1, math.ceil(recent[0] + window_seconds - self.now))
        )

    async def first_warning(self, key: str, *, cooldown_seconds: int) -> bool:
        if self.broken:
            raise ConnectionError("redis down")
        if self.warned_until.get(key, 0) > self.now:
            return False
        self.warned_until[key] = self.now + cooldown_seconds
        return True
