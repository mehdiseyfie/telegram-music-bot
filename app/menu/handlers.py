"""Navigation: /start, /menu and the main-menu buttons.

Handlers here are thin: no database, no rules -- they render a view for the
`user` the middleware provided and show it.

Every handlers module exposes `create_router()` rather than a module-level
router: aiogram attaches a router to exactly one parent, so a fresh one per
dispatcher is what lets each test (and `app/bot.py`) build its own.
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.core.telegram import show_in_place
from app.users.cache import UserContext

from .callbacks import MenuAction, MenuCB
from .views import main_menu


async def show_main_menu(message: Message, user: UserContext) -> None:
    text, keyboard = main_menu(user.language)
    await message.answer(text, reply_markup=keyboard)


async def back_to_main_menu(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    text, keyboard = main_menu(user.language)
    await show_in_place(callback, text, keyboard)


def create_router() -> Router:
    router = Router(name="menu")
    router.message.register(show_main_menu, Command("start", "menu"))
    router.callback_query.register(back_to_main_menu, MenuCB.filter(F.action == MenuAction.HOME))
    return router
