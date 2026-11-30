"""Stamp the update's ids on every log line it causes."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update, User

from app.core import context


class ContextMiddleware(BaseMiddleware):
    """Outer middleware on `update`. Sets the ContextVars that
    `app.core.context.ContextFilter` reads, and resets them afterwards so a
    reused task never carries the previous update's ids."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        from_user: User | None = data.get("event_from_user")
        update_token = context.update_id.set(event.update_id if isinstance(event, Update) else None)
        user_token = context.telegram_id.set(from_user.id if from_user else None)
        try:
            return await handler(event, data)
        finally:
            context.telegram_id.reset(user_token)
            context.update_id.reset(update_token)
