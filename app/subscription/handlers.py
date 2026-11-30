"""The "I've joined" button."""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import CallbackQuery

from app.core.cache import CacheBackend
from app.core.telegram import show_in_place
from app.i18n import t
from app.menu.views import main_menu
from app.users.cache import UserContext

from .callbacks import CheckMembershipCB
from .membership import is_member


async def check_again(
    callback: CallbackQuery,
    user: UserContext,
    cache: CacheBackend,
    bot: Bot,
    channel: str | None,
) -> None:
    joined = channel is None or await is_member(
        bot=bot, cache=cache, channel=channel, user_id=user.telegram_id, fresh=True
    )
    if not joined:
        await callback.answer(t("subscription.not_yet", user.language), show_alert=True)
        return
    await callback.answer(t("subscription.thanks", user.language))
    await show_in_place(callback, *main_menu(user.language))


def create_router() -> Router:
    router = Router(name="subscription")
    router.callback_query.register(check_again, CheckMembershipCB.filter())
    return router
