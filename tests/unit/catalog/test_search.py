"""`search_tracks` against FakeSpotify: ported from the legacy tests/test_spotify.py."""

from __future__ import annotations

from app.catalog.services import search_tracks
from tests.fakes import FakeSpotify
from tests.fakes.spotify import ids, track_page


async def found(spotify: FakeSpotify, queries: list[str], target: int) -> list[str]:
    return [
        t.id for t in await search_tracks(spotify=spotify, queries=queries, target_count=target)
    ]


async def test_pages_by_ten_and_stops_at_the_target(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [track_page(ids("a")), track_page(ids("b")), track_page(ids("c"))]

    assert await found(spotify, ["q"], 25) == ids("a") + ids("b") + ids("c", 5)
    assert [call[3] for call in spotify.calls] == [0, 10, 20]  # offsets


async def test_duplicates_are_skipped(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [
        track_page(["a", "b", "a", *ids("x", 7)]),
        track_page(["b", "c"], has_next=False),
    ]

    assert await found(spotify, ["q"], 50) == ["a", "b", *ids("x", 7), "c"]


async def test_returns_what_it_found_when_results_run_out(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [track_page(ids("a")), track_page(["b1", "b2"], has_next=False)]

    assert len(await found(spotify, ["q"], 100)) == 12
    assert len(spotify.calls) == 2


async def test_stops_when_spotify_reports_no_next_page(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [track_page(ids("a"), has_next=False), track_page(ids("b"))]

    assert len(await found(spotify, ["q"], 100)) == 10
    assert len(spotify.calls) == 1


async def test_respects_spotifys_offset_limit(spotify: FakeSpotify) -> None:
    spotify.track_pages["q"] = [track_page(ids(f"p{n}-")) for n in range(150)]

    assert len(await found(spotify, ["q"], 5000)) == 1000
    assert spotify.calls[-1][3] == 990


async def test_takes_a_page_from_each_query_in_turn(spotify: FakeSpotify) -> None:
    spotify.track_pages["q1"] = [track_page(ids("a")), track_page(ids("c"))]
    spotify.track_pages["q2"] = [track_page(["b1"], has_next=False)]

    assert await found(spotify, ["q1", "q2"], 15) == [*ids("a"), "b1", *ids("c", 4)]
    assert spotify.searched_queries() == ["q1", "q2", "q1"]


async def test_nothing_found(spotify: FakeSpotify) -> None:
    assert await found(spotify, ["q"], 50) == []
