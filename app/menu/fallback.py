"""Whatever no other router handled. Included last in `app/bot.py`.

- Plain text gets the main menu, so a user is never met with silence.
- An unrecognised button gets the main menu too. After the cutover, chats
  still hold messages from the legacy bot whose buttons (`song`,
  `genre_rock`, ...) mean nothing to this one; without this they would spin
  until Telegram gives up.
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from app.core.telegram import show_in_place
from app.users.cache import UserContext

from .views import main_menu


async def any_text(message: Message, user: UserContext) -> None:
    text, keyboard = main_menu(user.language)
    await message.answer(text, reply_markup=keyboard)


async def unknown_button(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    text, keyboard = main_menu(user.language)
    await show_in_place(callback, text, keyboard)


def create_router() -> Router:
    router = Router(name="fallback")
    router.message.register(any_text, F.text)
    router.callback_query.register(unknown_button)
    return router
