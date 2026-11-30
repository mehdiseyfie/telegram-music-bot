from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.core.config import settings
from app.i18n import Language, t

from .callbacks import CheckMembershipCB

# `/start join`: where the inline-mode "join" button lands. Any payload this bot
# does not recognise ends at the main menu once the user is a member.
INLINE_JOIN_PAYLOAD = "join"


def join_prompt_view(language: Language) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text=t("subscription.join_button", language), url=settings.CHANNEL_INVITE_LINK)
    keyboard.button(
        text=t("subscription.check_button", language), callback_data=CheckMembershipCB()
    )
    keyboard.adjust(1)
    return t("subscription.required", language), keyboard.as_markup()
