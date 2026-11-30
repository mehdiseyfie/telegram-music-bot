"""Statement builders for the playlists tables. Nothing here touches a session.

Every status change is a single `UPDATE ... WHERE status IN (...)`: the
`WHERE` is the state machine. A transition whose starting state no longer
holds matches no row, so two workers (or a worker and the stuck-build sweep)
can never both move the same playlist.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import Insert as PgInsert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.database.base import PlaylistId, column_values

from .models import IN_FLIGHT, IN_FLIGHT_PREDICATE, Playlist, PlaylistStatus, PlaylistTrack


def request_playlist_query(*, data: Playlist) -> PgInsert:
    """Insert a pending playlist, or nothing if the owner already has one in flight.

    `ON CONFLICT DO NOTHING` against the partial unique index: the conflict is
    a normal outcome here, not an error, and it leaves the transaction usable.
    """
    return (
        pg_insert(Playlist)
        .values(**column_values(data))
        .on_conflict_do_nothing(index_elements=["owner_id"], index_where=IN_FLIGHT_PREDICATE)
    )


def transition_query(
    *,
    playlist_id: PlaylistId,
    from_statuses: Iterable[PlaylistStatus],
    to_status: PlaylistStatus,
    **values: Any,
) -> sa.Update:
    return (
        sa.update(Playlist)
        .where(
            Playlist.id == playlist_id,
            Playlist.status.in_([status.value for status in from_statuses]),
        )
        .values(status=to_status.value, **values)
    )


def fail_stuck_query(*, updated_before: datetime.datetime, error_code: str) -> sa.Update:
    return (
        sa.update(Playlist)
        .where(
            Playlist.status.in_([status.value for status in IN_FLIGHT]),
            Playlist.updated_at < updated_before,
        )
        .values(status=PlaylistStatus.FAILED.value, error_code=error_code)
    )


def insert_tracks_query(*, rows: list[PlaylistTrack]) -> sa.Insert:
    return sa.insert(PlaylistTrack).values([column_values(row) for row in rows])
