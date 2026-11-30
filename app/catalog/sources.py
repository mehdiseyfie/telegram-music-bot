"""What a playlist can be built from, and the search queries for each.

Search query syntax: `field:"value"` restricts to a field. A value is quoted
so multi-word names work, and its own quotes are dropped because one would end
the quoted value early and turn the rest into free text.
"""

from __future__ import annotations

from enum import StrEnum

from .moods import MOOD_QUERIES, Mood


class SourceType(StrEnum):
    GENRE = "genre"
    MOOD = "mood"
    ARTIST = "artist"
    TRACK = "track"


def field_query(field: str, value: str) -> str:
    return f'{field}:"{value.replace('"', "")}"'


def genre_queries(genre: str) -> list[str]:
    """The genre list uses slugs ("hip-hop"); artist genres are usually spelled
    with spaces ("hip hop"), so both spellings are searched."""
    queries = [field_query("genre", genre)]
    if "-" in genre:
        queries.append(field_query("genre", genre.replace("-", " ")))
    return queries


def mood_queries(mood: Mood) -> list[str]:
    return list(MOOD_QUERIES[mood])
