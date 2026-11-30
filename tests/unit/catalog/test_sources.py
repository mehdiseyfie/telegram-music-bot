from __future__ import annotations

import re

from app.catalog.genres import GENRE_SET, GENRES
from app.catalog.moods import MOOD_QUERIES, Mood
from app.catalog.sources import field_query, genre_queries


def test_field_query_quotes_the_value_and_drops_its_own_quotes() -> None:
    assert field_query("artist", 'The "Real" Band') == 'artist:"The Real Band"'


def test_genre_queries_cover_both_spellings_of_a_slug() -> None:
    assert genre_queries("rock") == ['genre:"rock"']
    assert genre_queries("hip-hop") == ['genre:"hip-hop"', 'genre:"hip hop"']


def test_every_mood_has_queries() -> None:
    assert set(MOOD_QUERIES) == set(Mood)
    assert all(MOOD_QUERIES.values())


def test_genres_are_unique_sorted_slugs() -> None:
    """Slugs end up in callback data and search queries; keep them plain."""
    assert len(GENRE_SET) == len(GENRES)
    assert list(GENRES) == sorted(GENRES)
    assert all(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", genre) for genre in GENRES)
