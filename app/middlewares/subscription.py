"""Only channel members may use the bot.

Outer middleware on `update`, after `user` (the prompt is shown in the user's
language). A non-member's update is not handled; they get the join prompt
instead, and every button press is answered exactly once (the legacy bot
answered twice and Telegram rejected the second, docs/REVIEW.md #18).

Registered only when `CHANNEL_USERNAME` is set.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import InlineQueryResultsButton, TelegramObject, Update

from app.core.telegram import show_in_place
from app.i18n import t
from app.subscription.callbacks import CheckMembershipCB
from app.subscription.membership import is_member
from app.subscription.views import INLINE_JOIN_PAYLOAD, join_prompt_view
from app.users.cache import UserContext

logger = logging.getLogger(__name__)

CHECK_AGAIN = CheckMembershipCB().pack()


class SubscriptionMiddleware(BaseMiddleware):
    def __init__(self, *, channel: str) -> None:
        self.channel = channel

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: UserContext | None = data.get("user")
        if user is None or not isinstance(event, Update):
            return await handler(event, data)
        if event.callback_query is not None and event.callback_query.data == CHECK_AGAIN:
            return await handler(event, data)  # its handler checks, without the cache

        if await is_member(
            bot=data["bot"], cache=data["cache"], channel=self.channel, user_id=user.telegram_id
        ):
            return await handler(event, data)

        await self._prompt(event, user)
        return None

    async def _prompt(self, update: Update, user: UserContext) -> None:
        text, keyboard = join_prompt_view(user.language)
        if update.message is not None:
            await update.message.answer(text, reply_markup=keyboard)
        elif update.callback_query is not None:
            await update.callback_query.answer()
            await show_in_place(update.callback_query, text, keyboard)
        elif update.inline_query is not None:
            # No message to send; this button above the (empty) results opens
            # the bot's private chat, where the join prompt waits.
            await update.inline_query.answer(
                [],
                cache_time=0,
                is_personal=True,
                button=InlineQueryResultsButton(
                    text=t("subscription.inline_button", user.language),
                    start_parameter=INLINE_JOIN_PAYLOAD,
                ),
            )
