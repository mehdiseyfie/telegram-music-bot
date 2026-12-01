from __future__ import annotations

import pytest

from app.catalog.exceptions import UnknownChoiceError
from app.catalog.moods import MOOD_QUERIES, Mood
from app.catalog.services import find_tracks
from app.catalog.sources import SourceType
from tests.fakes import FakeSpotify
from tests.fakes.spotify import ids, make_artist, make_track, track_page


async def test_a_genre_searches_both_spellings(spotify: FakeSpotify) -> None:
    spotify.track_pages['genre:"hip-hop"'] = [track_page(["a"], has_next=False)]
    spotify.track_pages['genre:"hip hop"'] = [track_page(["b"], has_next=False)]

    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.GENRE, source_value="hip-hop", count=50
    )

    assert [t.id for t in selection.tracks] == ["a", "b"]
    assert selection.title == "Hip Hop Genre Playlist"


async def test_a_mood_searches_its_queries(spotify: FakeSpotify) -> None:
    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.MOOD, source_value="angry", count=50
    )

    assert spotify.searched_queries() == list(MOOD_QUERIES[Mood.ANGRY])
    assert selection.title == "Angry Mood Playlist"


async def test_an_artist_is_searched_by_name(spotify: FakeSpotify) -> None:
    spotify.add_artists(make_artist("ar1", name='The "Real" Band'))
    spotify.track_pages['artist:"The Real Band"'] = [track_page(ids("a", 3), has_next=False)]

    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.ARTIST, source_value="ar1", count=50
    )

    assert len(selection.tracks) == 3
    assert selection.title == 'Inspired by The "Real" Band'


async def test_a_track_leads_with_itself_then_its_artist_and_genres(spotify: FakeSpotify) -> None:
    spotify.add_tracks(make_track("seed", name="Seed", artist="Artist", artist_id="ar1"))
    spotify.add_artists(make_artist("ar1", genres=["indie rock", "dream pop", "shoegaze"]))
    spotify.track_pages['artist:"Artist"'] = [track_page(["x", "seed"], has_next=False)]
    spotify.track_pages['genre:"indie rock"'] = [track_page(["y"], has_next=False)]
    spotify.track_pages['genre:"dream pop"'] = [track_page(["z"], has_next=False)]

    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.TRACK, source_value="seed", count=10
    )

    # The seed leads and is not repeated; only the first two genres are searched.
    assert [t.id for t in selection.tracks] == ["seed", "x", "y", "z"]
    # Twice round: a query ends on an empty page, not on a missing `next`.
    assert spotify.searched_queries() == 2 * [
        'artist:"Artist"',
        'genre:"indie rock"',
        'genre:"dream pop"',
    ]
    assert selection.title == "Inspired by Seed"
    assert [c for c in spotify.calls if c[0] == "get_track"] == [("get_track", "seed")]  # once


async def test_a_track_whose_artist_has_no_genres(spotify: FakeSpotify) -> None:
    spotify.add_tracks(make_track("seed", artist_id="ar1"))
    spotify.add_artists(make_artist("ar1", genres=[]))

    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.TRACK, source_value="seed", count=5
    )

    assert [t.id for t in selection.tracks] == ["seed"]
    assert spotify.searched_queries() == ['artist:"Artist"']


async def test_the_count_caps_a_track_playlist(spotify: FakeSpotify) -> None:
    spotify.add_tracks(make_track("seed", artist_id="ar1"))
    spotify.add_artists(make_artist("ar1"))
    spotify.track_pages['artist:"Artist"'] = [track_page(ids("a"))]

    selection = await find_tracks(
        spotify=spotify, source_type=SourceType.TRACK, source_value="seed", count=4
    )

    assert len(selection.tracks) == 4


@pytest.mark.parametrize(
    "source_type, source_value",
    [
        (SourceType.GENRE, "not-a-genre"),
        (SourceType.MOOD, "grumpy"),
        (SourceType.ARTIST, "unknown-artist"),
        (SourceType.TRACK, "unknown-track"),
    ],
)
async def test_unknown_choices_are_rejected(
    spotify: FakeSpotify, source_type: SourceType, source_value: str
) -> None:
    with pytest.raises(UnknownChoiceError):
        await find_tracks(
            spotify=spotify, source_type=source_type, source_value=source_value, count=50
        )
    assert spotify.searched_queries() == []
