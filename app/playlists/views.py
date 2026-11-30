"""What the playlist screens look like. Text that came from Spotify (a playlist
title holds artist and track names) is escaped: the parse mode is HTML."""

from __future__ import annotations

import html

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.catalog.sources import SourceType
from app.i18n import Language, t
from app.menu.callbacks import MenuAction, MenuCB

from .callbacks import BuildCB, ChooseSizeCB
from .models import PLAYLIST_SIZES, Playlist

FAILURE_MESSAGES = {
    "no_tracks": "playlists.no_tracks",
    "unknown_choice": "errors.unknown_choice",
    "rate_limited": "playlists.rate_limited",
    "spotify_unavailable": "playlists.spotify_unavailable",
    "interrupted": "playlists.failed",
    "error": "playlists.failed",
}


def choose_size_view(
    language: Language, source: SourceType, value: str
) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    for count in PLAYLIST_SIZES:
        keyboard.button(
            text=t("playlists.size", language, count=count),
            callback_data=BuildCB(source=source, value=value, count=count),
        )
    keyboard.button(text=t("menu.back", language), callback_data=MenuCB(action=MenuAction.HOME))
    keyboard.adjust(len(PLAYLIST_SIZES), 1)
    return t("playlists.choose_size", language), keyboard.as_markup()


def building_view(language: Language) -> tuple[str, None]:
    return t("playlists.building", language), None


def ready_view(language: Language, playlist: Playlist) -> tuple[str, InlineKeyboardMarkup]:
    lines = [t("playlists.ready", language, title=html.escape(playlist.title or ""))]
    if playlist.track_count < playlist.requested_count:
        lines.append(
            t(
                "playlists.fewer_tracks",
                language,
                found=playlist.track_count,
                requested=playlist.requested_count,
            )
        )

    keyboard = InlineKeyboardBuilder()
    if playlist.url:
        keyboard.button(text=t("playlists.open", language), url=playlist.url)
    keyboard.button(
        text=t("playlists.another", language),
        callback_data=ChooseSizeCB(
            source=SourceType(playlist.source_type), value=playlist.source_value
        ),
    )
    keyboard.button(text=t("menu.back", language), callback_data=MenuCB(action=MenuAction.HOME))
    keyboard.adjust(1)
    return "\n\n".join(lines), keyboard.as_markup()


def failed_view(language: Language, error_code: str) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text=t("menu.back", language), callback_data=MenuCB(action=MenuAction.HOME))
    key = FAILURE_MESSAGES.get(error_code, "playlists.failed")
    return t(key, language), keyboard.as_markup()
