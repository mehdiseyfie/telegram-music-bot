"""The user's own settings: choosing a language."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.core.cache import CacheBackend
from app.core.database import Database
from app.core.telegram import show_in_place
from app.i18n import t
from app.menu.callbacks import MenuAction, MenuCB
from app.menu.views import main_menu

from .cache import UserContext, forget_user
from .callbacks import LanguageCB
from .services import change_language as change_language_service
from .views import language_picker


async def ask_language(message: Message, user: UserContext) -> None:
    text, keyboard = language_picker(user.language)
    await message.answer(text, reply_markup=keyboard)


async def open_language_picker(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    text, keyboard = language_picker(user.language)
    await show_in_place(callback, text, keyboard)


async def choose_language(
    callback: CallbackQuery,
    callback_data: LanguageCB,
    user: UserContext,
    database: Database,
    cache: CacheBackend,
) -> None:
    language = callback_data.language
    async with database.begin() as session:
        await change_language_service(session=session, user_id=user.id, language=language)
    # Only after the commit: forgetting earlier would let a concurrent update
    # re-cache the old language (see app/users/cache.py).
    await forget_user(cache, user.telegram_id)

    await callback.answer(t("language.changed", language))
    text, keyboard = main_menu(language)
    await show_in_place(callback, text, keyboard)


def create_router() -> Router:
    router = Router(name="users")
    router.message.register(ask_language, Command("language"))
    router.callback_query.register(
        open_language_picker, MenuCB.filter(F.action == MenuAction.LANGUAGE)
    )
    router.callback_query.register(choose_language, LanguageCB.filter())
    return router
