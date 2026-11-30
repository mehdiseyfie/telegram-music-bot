from __future__ import annotations

from app.catalog.selectors import (
    INLINE_CACHE_TTL,
    inline_cache_key,
    search_artists_for_inline,
    search_tracks_for_inline,
)
from tests.fakes import FakeSpotify, MockCacheBackend
from tests.fakes.spotify import make_artist, track_page


async def test_a_miss_asks_spotify_and_caches_for_an_hour(spotify: FakeSpotify) -> None:
    cache = MockCacheBackend()
    spotify.track_pages["Shape of You"] = [track_page(["a", "b"])]

    tracks = await search_tracks_for_inline(spotify=spotify, cache=cache, query="Shape of You")

    assert [t.id for t in tracks] == ["a", "b"]
    assert cache.ttls[inline_cache_key("track", "Shape of You")] == INLINE_CACHE_TTL


async def test_a_hit_does_not_ask_spotify(spotify: FakeSpotify) -> None:
    cache = MockCacheBackend()
    spotify.track_pages["q"] = [track_page(["a"])]
    await search_tracks_for_inline(spotify=spotify, cache=cache, query="q")

    again = await search_tracks_for_inline(spotify=spotify, cache=cache, query="q")

    assert [t.id for t in again] == ["a"]
    assert len(spotify.calls) == 1


async def test_case_and_spacing_share_one_cache_entry() -> None:
    assert inline_cache_key("track", "Shape  of you ") == inline_cache_key("track", "shape of YOU")
    assert inline_cache_key("track", "x") != inline_cache_key("artist", "x")


async def test_an_empty_query_asks_nobody(spotify: FakeSpotify) -> None:
    assert (
        await search_tracks_for_inline(spotify=spotify, cache=MockCacheBackend(), query="  ") == []
    )
    assert spotify.calls == []


async def test_artists_are_cached_separately(spotify: FakeSpotify) -> None:
    cache = MockCacheBackend()
    spotify.artist_results["Adele"] = [make_artist("ar1", name="Adele")]

    [artist] = await search_artists_for_inline(spotify=spotify, cache=cache, query="Adele")

    assert artist.name == "Adele"
    assert inline_cache_key("artist", "Adele") in cache.store


class BrokenCache(MockCacheBackend):
    async def get(self, key: str) -> str | None:
        raise ConnectionError("redis down")

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        raise ConnectionError("redis down")


async def test_a_broken_cache_only_costs_a_spotify_call(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [track_page(["a"])]

    tracks = await search_tracks_for_inline(spotify=spotify, cache=BrokenCache(), query="q")

    assert [t.id for t in tracks] == ["a"]


async def test_an_unreadable_cache_entry_is_refetched(spotify: FakeSpotify) -> None:
    cache = MockCacheBackend()
    await cache.set(inline_cache_key("track", "q"), '[{"not": "a track"}]')
    spotify.track_pages["q"] = [track_page(["a"])]

    tracks = await search_tracks_for_inline(spotify=spotify, cache=cache, query="q")

    assert [t.id for t in tracks] == ["a"]
