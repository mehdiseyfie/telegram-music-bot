"""Browsing: the menu's song / artist / mood / genre sections, deep links from
inline results, and inline mode itself.

Every path ends in the playlists domain's size picker (`ChooseSizeCB`).
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineQuery, Message

from app.core.cache import CacheBackend
from app.core.telegram import show_in_place
from app.exceptions import AppError
from app.integrations.spotify import SpotifyClient, SpotifyRateLimited, SpotifyUnavailable
from app.menu.callbacks import MenuAction, MenuCB
from app.menu.views import main_menu
from app.playlists.views import choose_size_view
from app.users.cache import UserContext

from .callbacks import GenrePageCB
from .deeplinks import decode_payload
from .inline import InlineKind, parse_inline_query
from .selectors import search_artists_for_inline, search_tracks_for_inline
from .sources import validate_source
from .views import (
    artist_result,
    genre_results,
    genres_view,
    moods_view,
    search_prompt_view,
    track_result,
)

logger = logging.getLogger(__name__)

# Results differ per user (language; membership in Phase 6), so Telegram must
# not hand one user's answer to another.
INLINE_CACHE_SECONDS = 300
# Telegram drops an inline answer that comes later than about ten seconds; give
# up on Spotify before that, so the user at least sees the spinner stop.
INLINE_SEARCH_SECONDS = 7
# How long Telegram may reuse an empty answer while Spotify is unavailable.
OUTAGE_CACHE_SECONDS = 5
MIN_SEARCH_LENGTH = 2


async def show_songs(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    await show_in_place(callback, *search_prompt_view(user.language, InlineKind.SONG))


async def show_artists(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    await show_in_place(callback, *search_prompt_view(user.language, InlineKind.ARTIST))


async def show_moods(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    await show_in_place(callback, *moods_view(user.language))


async def show_genres(callback: CallbackQuery, user: UserContext) -> None:
    await callback.answer()
    await show_in_place(callback, *genres_view(user.language, page=0))


async def show_genre_page(
    callback: CallbackQuery, callback_data: GenrePageCB, user: UserContext
) -> None:
    await callback.answer()
    await show_in_place(callback, *genres_view(user.language, page=callback_data.page))


async def open_deep_link(message: Message, command: CommandObject, user: UserContext) -> None:
    """`/start t_<id>` from a button under an inline result: straight to the size picker."""
    decoded = decode_payload(command.args or "")
    if decoded is not None:
        source, value = decoded
        try:
            validate_source(source, value)
        except AppError:
            decoded = None
    if decoded is None:
        # Not a link this bot wrote, or one for a genre that no longer exists.
        text, keyboard = main_menu(user.language)
        await message.answer(text, reply_markup=keyboard)
        return
    text, keyboard = choose_size_view(user.language, source, value)
    await message.answer(text, reply_markup=keyboard)


async def answer_inline_query(
    inline_query: InlineQuery,
    user: UserContext,
    spotify: SpotifyClient,
    cache: CacheBackend,
) -> None:
    kind, term = parse_inline_query(inline_query.query)
    results: list = []
    cache_time = INLINE_CACHE_SECONDS
    try:
        async with asyncio.timeout(INLINE_SEARCH_SECONDS):
            if kind is InlineKind.GENRE:
                results = genre_results(user.language, term)
            elif len(term) >= MIN_SEARCH_LENGTH:
                if kind is InlineKind.ARTIST:
                    artists = await search_artists_for_inline(
                        spotify=spotify, cache=cache, query=term
                    )
                    results = [artist_result(user.language, artist) for artist in artists]
                else:
                    tracks = await search_tracks_for_inline(
                        spotify=spotify, cache=cache, query=term
                    )
                    results = [track_result(user.language, track) for track in tracks]
    except TimeoutError:
        logger.info("inline search for %r took over %s s", term, INLINE_SEARCH_SECONDS)
        results, cache_time = [], 0  # nothing to remember: the next keystroke tries again
    except (SpotifyRateLimited, SpotifyUnavailable) as exc:
        # Expected while Spotify is down or rate limited: an empty answer, kept
        # briefly, and one log line -- not a traceback for every keystroke.
        logger.warning("inline search unavailable: %s", exc)
        results, cache_time = [], OUTAGE_CACHE_SECONDS

    try:
        await inline_query.answer(results, cache_time=cache_time, is_personal=True)
    except TelegramBadRequest as exc:
        if "query is too old" not in exc.message:
            raise
        # The user typed on or closed the chat; there is no one left to answer.
        logger.info("inline query %s expired before it was answered", inline_query.id)


def create_router() -> Router:
    router = Router(name="catalog")
    router.callback_query.register(show_songs, MenuCB.filter(F.action == MenuAction.SONGS))
    router.callback_query.register(show_artists, MenuCB.filter(F.action == MenuAction.ARTISTS))
    router.callback_query.register(show_moods, MenuCB.filter(F.action == MenuAction.MOODS))
    router.callback_query.register(show_genres, MenuCB.filter(F.action == MenuAction.GENRES))
    router.callback_query.register(show_genre_page, GenrePageCB.filter())
    # Only a /start that carries a payload; a bare /start is the menu's.
    router.message.register(open_deep_link, CommandStart(deep_link=True))
    router.inline_query.register(answer_inline_query)
    return router
