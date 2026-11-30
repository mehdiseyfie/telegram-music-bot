"""What a playlist can be built from, and the search queries for each.

Search query syntax: `field:"value"` restricts to a field. A value is quoted
so multi-word names work, and its own quotes are dropped because one would end
the quoted value early and turn the rest into free text.
"""

from __future__ import annotations

import re
from enum import StrEnum

from .exceptions import UnknownChoiceError
from .genres import GENRE_SET
from .moods import MOOD_QUERIES, Mood

# Spotify ids are 22 base-62 characters.
SPOTIFY_ID = re.compile(r"[0-9A-Za-z]{22}")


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


def display_name(slug: str) -> str:
    """A genre or mood slug as a person would write it: "hip-hop" -> "Hip Hop"."""
    return slug.replace("-", " ").title()


def mood_queries(mood: Mood) -> list[str]:
    return list(MOOD_QUERIES[mood])


def validate_source(source_type: SourceType, source_value: str) -> None:
    """Raise `UnknownChoiceError` unless the bot offers this genre or mood, or the
    value at least looks like a Spotify id. Cheap and offline: whether Spotify
    knows the id is only found out when the playlist is built."""
    match source_type:
        case SourceType.GENRE:
            valid = source_value in GENRE_SET
        case SourceType.MOOD:
            valid = source_value in Mood.__members__.values()
        case SourceType.ARTIST | SourceType.TRACK:
            valid = SPOTIFY_ID.fullmatch(source_value) is not None
    if not valid:
        raise UnknownChoiceError()
