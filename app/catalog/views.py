"""What the browsing screens and inline results look like.

Text from Spotify (track, artist names) is escaped: the parse mode is HTML.
Genre names are shown in English in every language -- they are proper names
of styles, and they are what the search finds.
"""

from __future__ import annotations

import html
import math

from aiogram.types import (
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.core.config import settings
from app.i18n import Language, t
from app.integrations.spotify import Artist, Track
from app.menu.callbacks import MenuAction, MenuCB
from app.playlists.callbacks import ChooseSizeCB

from .callbacks import GenrePageCB
from .deeplinks import start_link
from .genres import GENRES
from .inline import SWITCH_TEXT, InlineKind
from .moods import Mood
from .sources import SourceType, display_name

GENRES_PER_PAGE = 15
GENRE_COLUMNS = 3
INLINE_GENRE_RESULTS = 50  # Telegram's limit per answer

MOOD_LABELS = {
    Mood.HAPPY: "catalog.mood.happy",
    Mood.SAD: "catalog.mood.sad",
    Mood.ENERGETIC: "catalog.mood.energetic",
    Mood.CALM: "catalog.mood.calm",
    Mood.ROMANTIC: "catalog.mood.romantic",
    Mood.ANGRY: "catalog.mood.angry",
}


def _back(keyboard: InlineKeyboardBuilder, language: Language) -> None:
    keyboard.button(text=t("menu.back", language), callback_data=MenuCB(action=MenuAction.HOME))


# --- menu sections --------------------------------------------------------------


def search_prompt_view(language: Language, kind: InlineKind) -> tuple[str, InlineKeyboardMarkup]:
    """Songs and artists are found through inline mode, in this chat or any other."""
    keyboard = InlineKeyboardBuilder()
    keyboard.button(
        text=t(f"catalog.search_{kind.value}s", language),
        switch_inline_query_current_chat=SWITCH_TEXT[kind],
    )
    _back(keyboard, language)
    keyboard.adjust(1)
    text = t(f"catalog.{kind.value}s_prompt", language, bot=settings.BOT_USERNAME)
    return text, keyboard.as_markup()


def moods_view(language: Language) -> tuple[str, InlineKeyboardMarkup]:
    keyboard = InlineKeyboardBuilder()
    for mood in Mood:
        keyboard.button(
            text=t(MOOD_LABELS[mood], language),
            callback_data=ChooseSizeCB(source=SourceType.MOOD, value=mood.value),
        )
    _back(keyboard, language)
    keyboard.adjust(2, 2, 2, 1)
    return t("catalog.moods_title", language), keyboard.as_markup()


def genre_page_count() -> int:
    return max(1, math.ceil(len(GENRES) / GENRES_PER_PAGE))


def genres_view(language: Language, page: int) -> tuple[str, InlineKeyboardMarkup]:
    pages = genre_page_count()
    page = min(max(page, 0), pages - 1)
    start = page * GENRES_PER_PAGE
    on_page = GENRES[start : start + GENRES_PER_PAGE]

    keyboard = InlineKeyboardBuilder()
    for genre in on_page:
        keyboard.button(
            text=display_name(genre),
            callback_data=ChooseSizeCB(source=SourceType.GENRE, value=genre),
        )
    rows = [GENRE_COLUMNS] * math.ceil(len(on_page) / GENRE_COLUMNS)

    navigation = 0
    if page > 0:
        keyboard.button(
            text=t("catalog.previous", language), callback_data=GenrePageCB(page=page - 1)
        )
        navigation += 1
    if page < pages - 1:
        keyboard.button(text=t("catalog.next", language), callback_data=GenrePageCB(page=page + 1))
        navigation += 1
    if navigation:
        rows.append(navigation)

    keyboard.button(
        text=t("catalog.search_genres", language),
        switch_inline_query_current_chat=SWITCH_TEXT[InlineKind.GENRE],
    )
    _back(keyboard, language)
    keyboard.adjust(*rows, 1, 1)
    text = t("catalog.genres_title", language, page=page + 1, pages=pages)
    return text, keyboard.as_markup()


# --- inline results --------------------------------------------------------------


def _playlist_button(language: Language, source: SourceType, value: str) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text=t("catalog.make_playlist", language), url=start_link(source, value))
    return keyboard.as_markup()


def track_result(language: Language, track: Track) -> InlineQueryResultArticle:
    name = html.escape(track.name)
    artist = html.escape(track.artist_name or "")
    return InlineQueryResultArticle(
        id=f"t:{track.id}",
        title=track.name,
        description=track.artist_name,
        thumbnail_url=track.image_url,
        input_message_content=InputTextMessageContent(
            message_text=t("catalog.inline_track", language, name=name, artist=artist)
            + f"\nhttps://open.spotify.com/track/{track.id}",
        ),
        reply_markup=_playlist_button(language, SourceType.TRACK, track.id),
    )


def artist_result(language: Language, artist: Artist) -> InlineQueryResultArticle:
    return InlineQueryResultArticle(
        id=f"a:{artist.id}",
        title=artist.name,
        # Development Mode returns no follower counts or genres to describe an artist with.
        description=t("catalog.inline_artist_description", language),
        thumbnail_url=artist.image_url,
        input_message_content=InputTextMessageContent(
            message_text=t("catalog.inline_artist", language, name=html.escape(artist.name))
            + f"\nhttps://open.spotify.com/artist/{artist.id}",
        ),
        reply_markup=_playlist_button(language, SourceType.ARTIST, artist.id),
    )


def genre_results(language: Language, term: str) -> list[InlineQueryResultArticle]:
    wanted = term.casefold().replace(" ", "-")
    matches = [genre for genre in GENRES if wanted in genre]
    return [
        InlineQueryResultArticle(
            id=f"g:{genre}",
            title=display_name(genre),
            description=t("catalog.inline_genre_description", language, name=display_name(genre)),
            input_message_content=InputTextMessageContent(
                message_text=t("catalog.inline_genre", language, name=display_name(genre)),
            ),
            reply_markup=_playlist_button(language, SourceType.GENRE, genre),
        )
        for genre in matches[:INLINE_GENRE_RESULTS]
    ]
