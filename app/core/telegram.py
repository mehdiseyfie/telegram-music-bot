"""Small Telegram helpers shared by every domain's handlers and jobs."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Shown:
    """Where a screen ended up, so a job can replace it later."""

    chat_id: int
    message_id: int


async def edit_or_send(
    bot: Bot,
    *,
    chat_id: int,
    message_id: int | None,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Shown:
    """Replace message `message_id` in `chat_id`; send a new one if that is impossible.

    Editing keeps the chat tidy. It cannot work for a message Telegram no
    longer lets us touch (older than 48 hours, or deleted), so those get a
    fresh message. Replacing a screen with itself is a no-op, not an error.
    """
    if message_id is not None:
        try:
            await bot.edit_message_text(
                text=text, chat_id=chat_id, message_id=message_id, reply_markup=reply_markup
            )
            return Shown(chat_id=chat_id, message_id=message_id)
        except TelegramBadRequest as exc:
            # Telegram reports this only as prose; there is no error code to match.
            if "message is not modified" in exc.message:
                return Shown(chat_id=chat_id, message_id=message_id)
            logger.info("could not edit the message, sending a new one: %s", exc.message)

    sent = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    return Shown(chat_id=sent.chat.id, message_id=sent.message_id)


async def show_in_place(
    callback: CallbackQuery, text: str, reply_markup: InlineKeyboardMarkup | None = None
) -> Shown:
    """Replace the message whose button was pressed (see `edit_or_send`).

    A message Telegram delivers as `InaccessibleMessage`, or none at all (a
    button under an inline-mode result), gets a fresh message in the user's
    private chat.
    """
    bot = callback.bot
    assert bot is not None  # set by the dispatcher on every update it feeds
    message = callback.message
    if isinstance(message, Message):
        return await edit_or_send(
            bot,
            chat_id=message.chat.id,
            message_id=message.message_id,
            text=text,
            reply_markup=reply_markup,
        )
    return await edit_or_send(
        bot, chat_id=callback.from_user.id, message_id=None, text=text, reply_markup=reply_markup
    )
