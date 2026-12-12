"""An in-memory `SpotifyClient`: canned search pages, tracks and artists, and a
record of every call and every playlist "created"."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Sequence
from typing import Any

from app.integrations.spotify import SEARCH_PAGE_LIMIT, SpotifyNotFound
from app.integrations.spotify.schemas import (
    Album,
    Artist,
    ArtistRef,
    Page,
    SpotifyPlaylist,
    Track,
)


def make_track(
    track_id: str,
    *,
    name: str | None = None,
    artist: str = "Artist",
    artist_id: str = "ar1",
    album: str | None = "Album",
    isrc: str | None = None,
    artists: Sequence[tuple[str, str]] = (),
) -> Track:
    """`artists` ((id, name), ...) credits several artists instead of one."""
    return Track(
        id=track_id,
        name=name or track_id.upper(),
        uri=f"spotify:track:{track_id}",
        artists=[ArtistRef(id=i, name=n) for i, n in artists or [(artist_id, artist)]],
        album=Album(name=album) if album else None,
        duration_ms=180_000,
        external_ids={"isrc": isrc} if isrc else {},
    )


def make_artist(artist_id: str, *, name: str = "Artist", genres: Sequence[str] = ()) -> Artist:
    return Artist(id=artist_id, name=name, uri=f"spotify:artist:{artist_id}", genres=list(genres))


def track_page(ids: Sequence[str], *, has_next: bool = True) -> Page[Track]:
    return Page[Track](items=[make_track(i) for i in ids], next="more" if has_next else None)


def ids(prefix: str, n: int = SEARCH_PAGE_LIMIT) -> list[str]:
    return [f"{prefix}{i}" for i in range(n)]


class FakeSpotify:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        # query -> pages, served by offset // limit
        self.track_pages: dict[str, list[Page[Track]]] = {}
        self.artist_results: dict[str, list[Artist]] = {}
        self.tracks: dict[str, Track] = {}
        self.artists: dict[str, Artist] = {}
        self.playlists: dict[str, dict[str, Any]] = {}
        self._playlist_ids = itertools.count(1)
        self.closed = False
        # Set `gate` to hold every search until the test calls `gate.set()`.
        self.gate: asyncio.Event | None = None
        # Searches for these queries never answer (until cancelled).
        self.stalled_queries: set[str] = set()
        # method name -> exception that method raises
        self.failures: dict[str, Exception] = {}

    async def _enter(self, method: str) -> None:
        if self.gate is not None and method in ("search_tracks", "search_artists"):
            await self.gate.wait()
        if method in self.failures:
            raise self.failures[method]

    def add_tracks(self, *tracks: Track) -> None:
        self.tracks.update({track.id: track for track in tracks})

    def add_artists(self, *artists: Artist) -> None:
        self.artists.update({artist.id: artist for artist in artists})

    async def search_tracks(
        self, query: str, *, limit: int = SEARCH_PAGE_LIMIT, offset: int = 0
    ) -> Page[Track]:
        self.calls.append(("search_tracks", query, limit, offset))
        await self._enter("search_tracks")
        if query in self.stalled_queries:
            await asyncio.Event().wait()
        pages = self.track_pages.get(query, [])
        index = offset // SEARCH_PAGE_LIMIT
        return pages[index] if index < len(pages) else Page[Track](items=[], next=None)

    async def search_artists(self, query: str, *, limit: int = SEARCH_PAGE_LIMIT) -> Page[Artist]:
        self.calls.append(("search_artists", query, limit))
        await self._enter("search_artists")
        return Page[Artist](items=self.artist_results.get(query, [])[:limit])

    async def get_track(self, track_id: str) -> Track:
        self.calls.append(("get_track", track_id))
        await self._enter("get_track")
        try:
            return self.tracks[track_id]
        except KeyError:
            raise SpotifyNotFound(f"no track {track_id}", status=404) from None

    async def get_artist(self, artist_id: str) -> Artist:
        self.calls.append(("get_artist", artist_id))
        await self._enter("get_artist")
        try:
            return self.artists[artist_id]
        except KeyError:
            raise SpotifyNotFound(f"no artist {artist_id}", status=404) from None

    async def create_playlist(
        self, *, name: str, description: str, public: bool = True
    ) -> SpotifyPlaylist:
        self.calls.append(("create_playlist", name))
        await self._enter("create_playlist")
        playlist_id = f"pl{next(self._playlist_ids)}"
        self.playlists[playlist_id] = {"name": name, "description": description, "uris": []}
        return SpotifyPlaylist(
            id=playlist_id,
            external_urls={"spotify": f"https://open.spotify.com/playlist/{playlist_id}"},
        )

    async def add_playlist_items(self, playlist_id: str, uris: Sequence[str]) -> None:
        self.calls.append(("add_playlist_items", playlist_id, len(uris)))
        await self._enter("add_playlist_items")
        self.playlists[playlist_id]["uris"].extend(uris)

    async def close(self) -> None:
        self.closed = True

    def searched_queries(self) -> list[str]:
        return [call[1] for call in self.calls if call[0] == "search_tracks"]
