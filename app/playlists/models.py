"""Tables and constraints for the playlists domain. No queries, no rules.

A playlist row is created the moment a user asks for one (`pending`) and
moves through `building` to `ready` or `failed`. The row exists before the
Spotify playlist does, which is what lets the database refuse a second build
for the same user while one is running (`ONE_IN_FLIGHT_PER_OWNER`) -- the
double-click duplicates of the legacy bot -- and what lets a restart find
builds it interrupted.
"""

from __future__ import annotations

import uuid
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog.sources import SourceType
from app.core.database.base import PlaylistId, SQLBase, TimestampMixin, UserId


class PlaylistStatus(StrEnum):
    PENDING = "pending"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"


IN_FLIGHT = (PlaylistStatus.PENDING, PlaylistStatus.BUILDING)
PLAYLIST_SIZES = (50, 100)


def _sql_list(values: tuple[object, ...] | type[StrEnum]) -> str:
    return ", ".join(f"'{value}'" if isinstance(value, str) else str(value) for value in values)


# Named here rather than inline, so the code that relies on a constraint and the
# table that declares it cannot drift apart.
ONE_IN_FLIGHT_PER_OWNER = "playlists_one_in_flight_per_owner"
IN_FLIGHT_PREDICATE = sa.text(f"status IN ({_sql_list(IN_FLIGHT)})")


class Playlist(SQLBase, TimestampMixin):
    __tablename__ = "playlists"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="playlists_pk"),
        ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name="playlists_owner_fk", ondelete="CASCADE"
        ),
        UniqueConstraint("spotify_id", name="playlists_spotify_id_uc"),
        CheckConstraint(f"status IN ({_sql_list(PlaylistStatus)})", name="playlists_status_valid"),
        CheckConstraint(
            f"source_type IN ({_sql_list(SourceType)})", name="playlists_source_type_valid"
        ),
        CheckConstraint(
            f"requested_count IN ({_sql_list(PLAYLIST_SIZES)})",
            name="playlists_requested_count_valid",
        ),
        # At most one build per user at a time, enforced where it holds under concurrency.
        Index(
            ONE_IN_FLIGHT_PER_OWNER,
            "owner_id",
            unique=True,
            postgresql_where=IN_FLIGHT_PREDICATE,
        ),
        # For a future "my playlists" screen, paged newest first by keyset.
        Index("playlists_listing_idx", "owner_id", sa.desc("created_at"), sa.desc("id")),
    )

    owner_id: Mapped[UserId]
    source_type: Mapped[str] = mapped_column(String(16))
    source_value: Mapped[str] = mapped_column(String(100))
    requested_count: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(16), default=PlaylistStatus.PENDING.value)
    title: Mapped[str | None] = mapped_column(String(100), default=None)
    spotify_id: Mapped[str | None] = mapped_column(String(64), default=None)
    track_count: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(50), default=None)
    id: Mapped[PlaylistId] = mapped_column(default_factory=uuid.uuid4)

    @property
    def url(self) -> str | None:
        return f"https://open.spotify.com/playlist/{self.spotify_id}" if self.spotify_id else None


class PlaylistTrack(SQLBase):
    __tablename__ = "playlist_tracks"
    __table_args__ = (
        PrimaryKeyConstraint("playlist_id", "position", name="playlist_tracks_pk"),
        ForeignKeyConstraint(
            ["playlist_id"],
            ["playlists.id"],
            name="playlist_tracks_playlist_fk",
            ondelete="CASCADE",
        ),
    )

    playlist_id: Mapped[PlaylistId]
    position: Mapped[int] = mapped_column(SmallInteger)
    spotify_track_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(300))
    artist: Mapped[str | None] = mapped_column(String(300), default=None)
    album: Mapped[str | None] = mapped_column(String(300), default=None)
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
