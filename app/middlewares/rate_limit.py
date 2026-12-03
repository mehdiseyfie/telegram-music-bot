"""Drop updates from a user who sends too many, before they cost anything.

Outer middleware on `update`, right after `context` and before `user`: a flood
never reaches the database, Spotify or a handler. A dropped update is simply
not handled -- the legacy limiter "blocked" by returning False, which
python-telegram-bot ignored (docs/REVIEW.md #6).

Inline queries have their own, larger budget: Telegram sends one as the user
types, so a single search can be several updates.

If redis is unavailable the limiter lets everything through: a limiter outage
should not become a bot outage.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update, User

from app.core.ratelimit import RateLimiter
from app.i18n import language_from_telegram, t

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseMiddleware):
    def __init__(
        self, *, limiter: RateLimiter, limit: int, inline_limit: int, window_seconds: int
    ) -> None:
        self.limiter = limiter
        self.limit = limit
        self.inline_limit = inline_limit
        self.window_seconds = window_seconds

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        from_user: User | None = data.get("event_from_user")
        if from_user is None or not isinstance(event, Update):
            return await handler(event, data)

        inline = event.inline_query is not None
        bucket = "inline" if inline else "updates"
        try:
            decision = await self.limiter.hit(
                f"ratelimit:{bucket}:{from_user.id}",
                limit=self.inline_limit if inline else self.limit,
                window_seconds=self.window_seconds,
            )
        except Exception:
            logger.warning("rate limiter unavailable; letting the update through", exc_info=True)
            return await handler(event, data)

        if decision.allowed:
            return await handler(event, data)

        logger.info("rate limited for %ss", decision.retry_after)
        await self._tell(event, from_user, decision.retry_after)
        return None

    async def _tell(self, update: Update, user: User, retry_after: int) -> None:
        """Say so once per cooldown; answer every button press so it stops spinning."""
        try:
            warn = await self.limiter.first_warning(
                f"ratelimit:warned:{user.id}", cooldown_seconds=retry_after
            )
        except Exception:
            warn = False
        text = t(
            "errors.rate_limited", language_from_telegram(user.language_code), seconds=retry_after
        )
        try:
            if update.callback_query is not None:
                if warn:
                    await update.callback_query.answer(text, show_alert=True)
                else:
                    await update.callback_query.answer()
            elif update.message is not None and warn:
                await update.message.answer(text)
            # Inline queries are left unanswered: the client gives up on its own,
            # and an answer would only be cached as an empty result.
        except Exception:
            logger.warning("could not tell a rate-limited user", exc_info=True)
