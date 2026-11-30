"""What the main menu looks like. Views build text and keyboards; they never
send anything and never touch the database."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.i18n import Language, t

from .callbacks import MenuAction, MenuCB

MAIN_MENU_BUTTONS = (
    ("menu.discover_songs", MenuAction.SONGS),
    ("menu.explore_artists", MenuAction.ARTISTS),
    ("menu.playlist_by_mood", MenuAction.MOODS),
    ("menu.dive_into_genres", MenuAction.GENRES),
    ("menu.change_language", MenuAction.LANGUAGE),
)


def main_menu(language: Language) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    for key, action in MAIN_MENU_BUTTONS:
        keyboard.button(text=t(key, language), callback_data=MenuCB(action=action))
    keyboard.adjust(1)
    return t("menu.title", language), keyboard.as_markup()


def back_to_menu(language: Language) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text=t("menu.back", language), callback_data=MenuCB(action=MenuAction.HOME))
    return keyboard.as_markup()
