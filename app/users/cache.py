"""The per-update view of a user, cached so most updates touch no database.

The `user` middleware reads `user:{telegram_id}`; on a miss it registers the
user and stores the snapshot for `USER_CACHE_TTL` seconds. Anything that
changes a cached field must call `forget_user` **after its transaction has
committed** -- forgetting first lets a concurrent update re-cache the old row
(the legacy bot lost language choices exactly that way, docs/REVIEW.md #5).

The cache is an optimisation, never the source of truth: every helper here
treats a cache failure as a miss and logs it, so a redis outage makes the bot
slower, not broken.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass

from app.core.cache import CacheBackend
from app.core.database.base import UserId
from app.i18n import Language

from .models import User

logger = logging.getLogger(__name__)

USER_CACHE_NAMESPACE = "user"
USER_CACHE_TTL = 600  # seconds


@dataclass(frozen=True, slots=True)
class UserContext:
    id: UserId
    telegram_id: int
    language: Language

    @classmethod
    def from_user(cls, user: User) -> UserContext:
        return cls(id=user.id, telegram_id=user.telegram_id, language=Language(user.language))

    def dumps(self) -> str:
        return json.dumps({
            "id": str(self.id),
            "telegram_id": self.telegram_id,
            "language": self.language.value,
        })

    @classmethod
    def loads(cls, raw: str) -> UserContext:
        data = json.loads(raw)
        return cls(
            id=UserId(uuid.UUID(data["id"])),
            telegram_id=int(data["telegram_id"]),
            language=Language(data["language"]),
        )


def user_cache_key(telegram_id: int) -> str:
    return f"{USER_CACHE_NAMESPACE}:{telegram_id}"


async def get_cached_user(cache: CacheBackend, telegram_id: int) -> UserContext | None:
    try:
        raw = await cache.get(user_cache_key(telegram_id))
    except Exception:
        logger.warning("user cache read failed; falling back to the database", exc_info=True)
        return None
    if raw is None:
        return None
    try:
        return UserContext.loads(raw)
    except (ValueError, KeyError, TypeError):
        # An entry written by an older version of this code: treat it as a miss.
        logger.warning("discarding an unreadable user cache entry")
        return None


async def cache_user(cache: CacheBackend, user: UserContext) -> None:
    try:
        await cache.set(user_cache_key(user.telegram_id), user.dumps(), expire=USER_CACHE_TTL)
    except Exception:
        logger.warning("user cache write failed", exc_info=True)


async def forget_user(cache: CacheBackend, telegram_id: int) -> None:
    try:
        await cache.delete(user_cache_key(telegram_id))
    except Exception:
        # The stale entry expires after USER_CACHE_TTL at the latest.
        logger.warning("user cache delete failed", exc_info=True)
