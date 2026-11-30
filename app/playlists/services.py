"""Writes and business rules for the playlists domain.

The life of a playlist, one service per step:

    request_playlist   (handler)  -> pending        one in flight per user
    start_building     (job)      pending -> building
    complete_playlist  (job)      building -> ready, tracks saved, atomically
    fail_playlist      (job)      pending|building -> failed
    fail_stuck_playlists (startup, CLI)  in flight too long -> failed

None of them talks to Spotify: the job does that between two short
transactions, never inside one.
"""

from __future__ import annotations

import datetime
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.sources import SourceType, validate_source
from app.core.database.base import PlaylistId, UserId, utcnow
from app.integrations.spotify import Track

from .exceptions import InvalidPlaylistSizeError, PlaylistInFlightError
from .models import IN_FLIGHT, PLAYLIST_SIZES, Playlist, PlaylistStatus, PlaylistTrack
from .queries import (
    fail_stuck_query,
    insert_tracks_query,
    request_playlist_query,
    transition_query,
)

logger = logging.getLogger(__name__)

TITLE_MAX = 100  # playlists.title
TRACK_TEXT_MAX = 300  # playlist_tracks.name / artist / album


class PlaylistStateError(RuntimeError):
    """A transition found the playlist in an unexpected state -- for example the
    stuck-build sweep failed it while its job was still running."""


async def request_playlist(
    *,
    session: AsyncSession,
    owner_id: UserId,
    source_type: SourceType,
    source_value: str,
    count: int,
) -> Playlist:
    """Record a request for a playlist. The build itself is a job's business.

    Raises `UnknownChoiceError` for a source the bot does not offer,
    `InvalidPlaylistSizeError` for a size it does not offer, and
    `PlaylistInFlightError` when the user's previous playlist is still building.
    """
    validate_source(source_type, source_value)
    if count not in PLAYLIST_SIZES:
        raise InvalidPlaylistSizeError()

    query = request_playlist_query(
        data=Playlist(
            owner_id=owner_id,
            source_type=source_type.value,
            source_value=source_value,
            requested_count=count,
        )
    )
    playlist = await session.scalar(query.returning(Playlist))
    if playlist is None:
        raise PlaylistInFlightError()
    return playlist


async def start_building(*, session: AsyncSession, playlist_id: PlaylistId) -> Playlist | None:
    """Claim a pending playlist for building. None when it is no longer pending,
    which makes running the same job twice harmless."""
    query = transition_query(
        playlist_id=playlist_id,
        from_statuses=[PlaylistStatus.PENDING],
        to_status=PlaylistStatus.BUILDING,
    )
    return await session.scalar(query.returning(Playlist))


async def complete_playlist(
    *,
    session: AsyncSession,
    playlist_id: PlaylistId,
    spotify_id: str,
    title: str,
    tracks: list[Track],
) -> Playlist:
    """Mark the playlist ready and save its tracks, in the caller's transaction."""
    query = transition_query(
        playlist_id=playlist_id,
        from_statuses=[PlaylistStatus.BUILDING],
        to_status=PlaylistStatus.READY,
        spotify_id=spotify_id,
        title=title[:TITLE_MAX],
        track_count=len(tracks),
        error_code=None,
    )
    playlist = await session.scalar(query.returning(Playlist))
    if playlist is None:
        raise PlaylistStateError(f"playlist {playlist_id} is no longer building")

    if tracks:
        await session.execute(
            insert_tracks_query(
                rows=[
                    PlaylistTrack(
                        playlist_id=playlist_id,
                        position=position,
                        spotify_track_id=track.id,
                        name=track.name[:TRACK_TEXT_MAX],
                        artist=_clip(track.artist_name),
                        album=_clip(track.album.name if track.album else None),
                        duration_ms=track.duration_ms,
                    )
                    for position, track in enumerate(tracks)
                ]
            )
        )
    return playlist


async def fail_playlist(
    *, session: AsyncSession, playlist_id: PlaylistId, error_code: str
) -> Playlist | None:
    """Mark an in-flight playlist failed, releasing the owner's in-flight slot."""
    query = transition_query(
        playlist_id=playlist_id,
        from_statuses=IN_FLIGHT,
        to_status=PlaylistStatus.FAILED,
        error_code=error_code,
    )
    return await session.scalar(query.returning(Playlist))


async def fail_stuck_playlists(
    *, session: AsyncSession, older_than: datetime.timedelta, error_code: str = "interrupted"
) -> int:
    """Fail every playlist still in flight after `older_than`, and say how many.

    Jobs run inside the bot process, so a restart abandons whatever was being
    built; without this sweep those users could never ask for a playlist again.
    """
    result = await session.execute(
        fail_stuck_query(updated_before=utcnow() - older_than, error_code=error_code)
    )
    count = result.rowcount or 0  # type: ignore[attr-defined]
    if count:
        logger.warning("failed %s playlist build(s) left in flight", count)
    return count


def _clip(value: str | None) -> str | None:
    return value[:TRACK_TEXT_MAX] if value else value
