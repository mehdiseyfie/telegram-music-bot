"""Asking for a playlist. The build itself runs in a job (`jobs.py`).

The handler answers within a database round trip: it records the request,
shows "building...", and submits the build. A second request while one is
building is refused by the database (`PlaylistInFlightError`, shown as an
alert by `on_error`) -- the legacy bot built a duplicate per double tap.
"""

from __future__ import annotations

import functools

from aiogram import Bot, Router
from aiogram.types import CallbackQuery

from app.catalog.similarity import SimilaritySources
from app.catalog.sources import validate_source
from app.core.database import Database
from app.core.jobs import JobRunner
from app.core.telegram import show_in_place
from app.integrations.spotify import SpotifyClient
from app.users.cache import UserContext

from .callbacks import BuildCB, ChooseSizeCB
from .jobs import BuildRequest, ErrorCode, build_playlist
from .services import fail_playlist
from .services import request_playlist as request_playlist_service
from .views import building_view, choose_size_view


async def choose_size(
    callback: CallbackQuery, callback_data: ChooseSizeCB, user: UserContext
) -> None:
    validate_source(callback_data.source, callback_data.value)
    await callback.answer()
    text, keyboard = choose_size_view(user.language, callback_data.source, callback_data.value)
    await show_in_place(callback, text, keyboard)


async def build(
    callback: CallbackQuery,
    callback_data: BuildCB,
    user: UserContext,
    database: Database,
    spotify: SpotifyClient,
    similarity: SimilaritySources,
    jobs: JobRunner,
    bot: Bot,
) -> None:
    async with database.begin() as session:
        playlist = await request_playlist_service(
            session=session,
            owner_id=user.id,
            source_type=callback_data.source,
            source_value=callback_data.value,
            count=callback_data.count,
        )
    await callback.answer()

    text, keyboard = building_view(user.language)
    try:
        shown = await show_in_place(callback, text, keyboard)
    except Exception:
        # Without a message to report into there is no build; free the user's slot.
        async with database.begin() as session:
            await fail_playlist(
                session=session, playlist_id=playlist.id, error_code=ErrorCode.ERROR
            )
        raise

    request = BuildRequest(
        playlist_id=playlist.id,
        chat_id=shown.chat_id,
        message_id=shown.message_id,
        language=user.language,
    )
    jobs.submit(
        f"build-playlist:{playlist.id}",
        functools.partial(
            build_playlist,
            database=database,
            spotify=spotify,
            similarity=similarity,
            bot=bot,
            request=request,
        ),
    )


def create_router() -> Router:
    router = Router(name="playlists")
    router.callback_query.register(choose_size, ChooseSizeCB.filter())
    router.callback_query.register(build, BuildCB.filter())
    return router
