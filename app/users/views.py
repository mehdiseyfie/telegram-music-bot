from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.i18n import Language, t
from app.menu.views import back_to_menu

from .callbacks import LanguageCB

# Each language is offered in its own name, so a user who picked the wrong one
# can still find their way back.
LANGUAGE_LABELS = {
    Language.EN: "🇬🇧 English",
    Language.FA: "🇮🇷 فارسی",
}


def language_picker(language: Language) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    for option, label in LANGUAGE_LABELS.items():
        keyboard.button(text=label, callback_data=LanguageCB(language=option))
    keyboard.adjust(len(LANGUAGE_LABELS))
    keyboard.attach(InlineKeyboardBuilder.from_markup(back_to_menu(language)))
    return t("language.prompt", language), keyboard.as_markup()
