"""Building a playlist, in the background.

    tx 1     pending -> building        (no row: someone else has it; stop)
    no tx    find the tracks, create the Spotify playlist, add the tracks
    tx 2     building -> ready + track rows, atomically
    then     replace the user's "building..." message with the result

Any failure fails the playlist (releasing the user's in-flight slot) and tells
the user, in their language, what happened. Nothing is ever created on
Spotify for a search that found no tracks.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup

from app.catalog.exceptions import UnknownChoiceError
from app.catalog.services import find_tracks
from app.catalog.similarity import SimilaritySources
from app.catalog.sources import SourceType
from app.core.config import settings
from app.core.database import Database
from app.core.database.base import PlaylistId
from app.core.telegram import edit_or_send
from app.i18n import Language
from app.integrations.spotify import SpotifyClient, SpotifyRateLimited, SpotifyUnavailable

from .services import complete_playlist, fail_playlist, start_building
from .views import failed_view, ready_view

logger = logging.getLogger(__name__)

# Spotify's limit on a playlist name, with room to spare for the track count.
SPOTIFY_NAME_MAX = 100


class ErrorCode(StrEnum):
    NO_TRACKS = "no_tracks"
    UNKNOWN_CHOICE = "unknown_choice"
    RATE_LIMITED = "rate_limited"
    SPOTIFY_UNAVAILABLE = "spotify_unavailable"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class BuildRequest:
    """Everything the job needs, as plain values: no ORM rows, no updates."""

    playlist_id: PlaylistId
    chat_id: int
    message_id: int
    language: Language


async def build_playlist(
    *,
    database: Database,
    spotify: SpotifyClient,
    similarity: SimilaritySources,
    bot: Bot,
    request: BuildRequest,
) -> None:
    async with database.begin() as session:
        playlist = await start_building(session=session, playlist_id=request.playlist_id)
    if playlist is None:
        logger.info("playlist %s is not pending any more; nothing to build", request.playlist_id)
        return

    spotify_id: str | None = None
    try:
        selection = await find_tracks(
            spotify=spotify,
            similarity=similarity,
            source_type=SourceType(playlist.source_type),
            source_value=playlist.source_value,
            count=playlist.requested_count,
        )
        if not selection.tracks:
            await _fail(database, bot, request, ErrorCode.NO_TRACKS)
            return

        created = await spotify.create_playlist(
            name=spotify_name(selection.title, len(selection.tracks)),
            description=f"Created by @{settings.BOT_USERNAME}",
            public=True,
        )
        spotify_id = created.id
        await spotify.add_playlist_items(created.id, [track.uri for track in selection.tracks])

        async with database.begin() as session:
            done = await complete_playlist(
                session=session,
                playlist_id=request.playlist_id,
                spotify_id=created.id,
                title=selection.title,
                tracks=selection.tracks,
            )
    except UnknownChoiceError:
        await _fail(database, bot, request, ErrorCode.UNKNOWN_CHOICE, orphan=spotify_id)
    except SpotifyRateLimited:
        await _fail(database, bot, request, ErrorCode.RATE_LIMITED, orphan=spotify_id)
    except SpotifyUnavailable:
        await _fail(database, bot, request, ErrorCode.SPOTIFY_UNAVAILABLE, orphan=spotify_id)
    except Exception:
        logger.exception("building playlist %s failed", request.playlist_id)
        await _fail(database, bot, request, ErrorCode.ERROR, orphan=spotify_id)
    else:
        await _show(bot, request, *ready_view(request.language, done))


def spotify_name(title: str, track_count: int) -> str:
    suffix = f" ({track_count} tracks)"
    return title[: SPOTIFY_NAME_MAX - len(suffix)] + suffix


async def _fail(
    database: Database,
    bot: Bot,
    request: BuildRequest,
    error_code: ErrorCode,
    *,
    orphan: str | None = None,
) -> None:
    if orphan is not None:
        # Unfollowing it is unverified in Development Mode (docs/REVIEW.md #11), so
        # leave a trail for removing it by hand instead.
        logger.error(
            "playlist %s failed after Spotify playlist %s was created", request.playlist_id, orphan
        )
    try:
        async with database.begin() as session:
            await fail_playlist(
                session=session, playlist_id=request.playlist_id, error_code=error_code
            )
    finally:
        # Tell the user even if recording the failure did not work.
        await _show(bot, request, *failed_view(request.language, error_code))


async def _show(
    bot: Bot, request: BuildRequest, text: str, markup: InlineKeyboardMarkup | None
) -> None:
    try:
        await edit_or_send(
            bot,
            chat_id=request.chat_id,
            message_id=request.message_id,
            text=text,
            reply_markup=markup,
        )
    except Exception:
        logger.warning("could not show the playlist result to the user", exc_info=True)
