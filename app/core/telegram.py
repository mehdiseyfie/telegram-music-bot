"""Small Telegram helpers shared by every domain's handlers."""

from __future__ import annotations

import logging

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

logger = logging.getLogger(__name__)


async def show_in_place(
    callback: CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup | None = None
) -> None:
    """Replace the message whose button was pressed; send a new one if that is impossible.

    Editing keeps the chat tidy. It cannot work for a message Telegram no
    longer lets us touch (older than 48 hours: `InaccessibleMessage`), or one
    sent through inline mode (no `message` at all), so those get a fresh
    message instead. Pressing a button that leads to the screen already shown
    is a no-op, not an error.
    """
    message = callback.message
    if isinstance(message, Message):
        try:
            await message.edit_text(text, reply_markup=reply_markup)
            return
        except TelegramBadRequest as exc:
            # Telegram reports this only as prose; there is no error code to match.
            if "message is not modified" in exc.message:
                return
            logger.info("could not edit the message, sending a new one: %s", exc.message)

    bot = callback.bot
    assert bot is not None  # set by the dispatcher on every update it feeds
    await bot.send_message(callback.from_user.id, text, reply_markup=reply_markup)
