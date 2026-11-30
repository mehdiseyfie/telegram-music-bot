"""Callback data for the main menu. Each field is typed, so a modified client
sending `m:anything` is rejected by the filter before any handler runs."""

from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData


class MenuAction(StrEnum):
    HOME = "home"
    SONGS = "songs"
    ARTISTS = "artists"
    MOODS = "moods"
    GENRES = "genres"
    LANGUAGE = "language"


class MenuCB(CallbackData, prefix="m"):
    action: MenuAction
