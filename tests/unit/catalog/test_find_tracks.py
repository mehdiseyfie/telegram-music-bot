from __future__ import annotations

import pytest

from app.catalog.exceptions import UnknownChoiceError
from app.catalog.moods import MOOD_QUERIES, Mood
from app.catalog.services import find_tracks
from app.catalog.similarity import SimilaritySources
from app.catalog.sources import SourceType
from tests.fakes import FakeSpotify
from tests.fakes.spotify import track_page


async def test_a_genre_searches_both_spellings(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    spotify.track_pages['genre:"hip-hop"'] = [track_page(["a"], has_next=False)]
    spotify.track_pages['genre:"hip hop"'] = [track_page(["b"], has_next=False)]

    selection = await find_tracks(
        spotify=spotify,
        similarity=similarity,
        source_type=SourceType.GENRE,
        source_value="hip-hop",
        count=50,
    )

    assert [t.id for t in selection.tracks] == ["a", "b"]
    assert selection.title == "Hip Hop Genre Playlist"


async def test_a_mood_searches_its_queries(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    selection = await find_tracks(
        spotify=spotify,
        similarity=similarity,
        source_type=SourceType.MOOD,
        source_value="angry",
        count=50,
    )

    assert spotify.searched_queries() == list(MOOD_QUERIES[Mood.ANGRY])
    assert selection.title == "Angry Mood Playlist"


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
    spotify: FakeSpotify,
    similarity: SimilaritySources,
    source_type: SourceType,
    source_value: str,
) -> None:
    with pytest.raises(UnknownChoiceError):
        await find_tracks(
            spotify=spotify,
            similarity=similarity,
            source_type=source_type,
            source_value=source_value,
            count=50,
        )
    assert spotify.searched_queries() == []
