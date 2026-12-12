"""An in-memory `DeezerClient`: a small catalog of artists, related artists,
top tracks, album genres and ISRCs, and a record of every call."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.integrations.deezer import (
    RELATED_LIMIT,
    TOP_LIMIT,
    DeezerAlbum,
    DeezerArtist,
    DeezerTrack,
)


class FakeDeezer:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.artists: dict[int, DeezerArtist] = {}
        self.related: dict[int, list[int]] = {}
        self.top: dict[int, list[DeezerTrack]] = {}
        self.genres: dict[int, list[str]] = {}  # album id -> genres
        self.isrcs: dict[str, DeezerTrack] = {}
        # Set to make every call raise it (a Deezer outage).
        self.failure: Exception | None = None
        self._track_ids = 0
        self.closed = False

    def add_artist(
        self,
        artist_id: int,
        name: str,
        *,
        genres: list[str] | None = None,
        titles: Sequence[str] = (),
        related: list[int] | None = None,
    ) -> DeezerArtist:
        """An artist whose top tracks (on one album) carry `titles` and `genres`."""
        artist = DeezerArtist(id=artist_id, name=name)
        self.artists[artist_id] = artist
        album = DeezerAlbum(id=artist_id * 1000, title=f"{name} album")
        self.genres[album.id] = list(genres or [])
        self.top[artist_id] = [self._track(t, artist, album) for t in titles]
        if related is not None:
            self.related[artist_id] = related
        return artist

    def add_isrc(self, isrc: str, artist_id: int, title: str = "Song") -> None:
        self.isrcs[isrc] = self._track(title, self.artists[artist_id], None, isrc=isrc)

    def _track(
        self, title: str, artist: DeezerArtist, album: DeezerAlbum | None, isrc: str | None = None
    ) -> DeezerTrack:
        self._track_ids += 1
        return DeezerTrack(id=self._track_ids, title=title, isrc=isrc, artist=artist, album=album)

    def _enter(self, *call: Any) -> None:
        self.calls.append(call)
        if self.failure is not None:
            raise self.failure

    async def track_by_isrc(self, isrc: str) -> DeezerTrack | None:
        self._enter("track_by_isrc", isrc)
        return self.isrcs.get(isrc.upper())

    async def related_artists(
        self, artist_id: int, *, limit: int = RELATED_LIMIT
    ) -> list[DeezerArtist]:
        self._enter("related_artists", artist_id)
        return [self.artists[i] for i in self.related.get(artist_id, [])][:limit]

    async def artist_top_tracks(
        self, artist_id: int, *, limit: int = TOP_LIMIT
    ) -> list[DeezerTrack]:
        self._enter("artist_top_tracks", artist_id)
        return self.top.get(artist_id, [])[:limit]

    async def album_genres(self, album_id: int) -> list[str]:
        self._enter("album_genres", album_id)
        return self.genres.get(album_id, [])

    async def close(self) -> None:
        self.closed = True
