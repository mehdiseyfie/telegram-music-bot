"""Register the sender on first contact and hand handlers a `user`.

Every update from a person carries a `user: UserContext` into its handler
(id, Telegram id, language), so no handler looks a user up itself and no entry
path can forget to create the row (docs/REVIEW.md #15).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User

from app.core.cache import CacheBackend
from app.core.database import Database
from app.users.cache import UserContext, cache_user, get_cached_user
from app.users.services import register_user

USER_KEY = "user"


class UserMiddleware(BaseMiddleware):
    """Outer middleware on `update`, after aiogram's own `UserContextMiddleware`
    (which provides `event_from_user`).

    A cache hit costs no database round trip. On a miss the user is registered
    in its own short transaction -- committed before the handler runs, so a
    handler that fails does not take the registration down with it.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        from_user: User | None = data.get("event_from_user")
        if from_user is None or from_user.is_bot:
            # Channel posts, service updates: nothing to register.
            return await handler(event, data)

        cache: CacheBackend = data["cache"]
        user = await get_cached_user(cache, from_user.id)
        if user is None:
            database: Database = data["database"]
            async with database.begin() as session:
                row = await register_user(
                    session=session,
                    telegram_id=from_user.id,
                    username=from_user.username,
                    language_code=from_user.language_code,
                )
            user = UserContext.from_user(row)
            await cache_user(cache, user)

        data[USER_KEY] = user
        return await handler(event, data)
