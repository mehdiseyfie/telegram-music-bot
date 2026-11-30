"""Finding the tracks for a playlist.

Development Mode leaves /search as the only way to discover tracks, capped at
10 results per request, so a 100-track playlist is ten or more searches. They
run one page at a time, round-robin over the queries, and stop as soon as
there are enough distinct tracks.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.integrations.spotify import (
    SEARCH_PAGE_LIMIT,
    SpotifyClient,
    SpotifyNotFound,
    Track,
)

from .exceptions import UnknownChoiceError
from .genres import GENRE_SET
from .moods import Mood
from .sources import SourceType, field_query, genre_queries, mood_queries

logger = logging.getLogger(__name__)

# Spotify rejects a search whose offset + limit goes past this.
SEARCH_MAX_OFFSET = 1000
# How many of the seed artist's genres a track-based playlist searches.
SEED_GENRES = 2


@dataclass(frozen=True, slots=True)
class TrackSelection:
    tracks: list[Track]
    # The playlist's name on Spotify, without the track count. English on
    # purpose: it is shown on Spotify, to anyone the user shares it with.
    title: str


async def search_tracks(
    *, spotify: SpotifyClient, queries: list[str], target_count: int
) -> list[Track]:
    """Up to `target_count` distinct tracks for `queries`.

    Takes one page from each query in turn, so a mood or a seed track mixes its
    sources instead of exhausting the first one. Returns fewer tracks when the
    queries run out of results.
    """
    tracks: list[Track] = []
    seen: set[str] = set()
    offsets = dict.fromkeys(queries, 0)  # the queries that may still have results

    while offsets and len(tracks) < target_count:
        for query in list(offsets):
            offset = offsets[query]
            page = await spotify.search_tracks(query, limit=SEARCH_PAGE_LIMIT, offset=offset)
            for track in page.items:
                if track.id not in seen:
                    seen.add(track.id)
                    tracks.append(track)
                    if len(tracks) == target_count:
                        return tracks

            offset += SEARCH_PAGE_LIMIT
            exhausted = not page.next or not page.items
            if exhausted or offset + SEARCH_PAGE_LIMIT > SEARCH_MAX_OFFSET:
                del offsets[query]
            else:
                offsets[query] = offset
    return tracks


async def find_tracks(
    *, spotify: SpotifyClient, source_type: SourceType, source_value: str, count: int
) -> TrackSelection:
    """The tracks and title for a playlist built from one genre, mood, artist or track.

    Raises `UnknownChoiceError` for a genre or mood the bot does not offer, or
    an artist or track Spotify does not know.
    """
    match source_type:
        case SourceType.GENRE:
            if source_value not in GENRE_SET:
                raise UnknownChoiceError()
            tracks = await search_tracks(
                spotify=spotify, queries=genre_queries(source_value), target_count=count
            )
            title = f"{_display(source_value)} Genre Playlist"

        case SourceType.MOOD:
            try:
                mood = Mood(source_value)
            except ValueError:
                raise UnknownChoiceError() from None
            tracks = await search_tracks(
                spotify=spotify, queries=mood_queries(mood), target_count=count
            )
            title = f"{_display(mood.value)} Mood Playlist"

        case SourceType.ARTIST:
            try:
                artist = await spotify.get_artist(source_value)
            except SpotifyNotFound:
                raise UnknownChoiceError() from None
            tracks = await search_tracks(
                spotify=spotify, queries=[field_query("artist", artist.name)], target_count=count
            )
            title = f"Inspired by {artist.name}"

        case SourceType.TRACK:
            tracks, title = await _tracks_like(spotify=spotify, track_id=source_value, count=count)

    logger.info("found %s of %s tracks for %s %s", len(tracks), count, source_type, source_value)
    return TrackSelection(tracks=tracks, title=title)


async def _tracks_like(
    *, spotify: SpotifyClient, track_id: str, count: int
) -> tuple[list[Track], str]:
    """The seed track first, then tracks by its first artist mixed with tracks
    from that artist's genres. The seed is fetched once and reused (the legacy
    bot fetched it twice).

    As of 2026-12-01 Development Mode returns artists with `genres: []` (checked
    live, Radiohead included), so in practice this is the seed plus the artist's
    own tracks. The genre half stays for when Spotify fills the field again.
    """
    try:
        seed = await spotify.get_track(track_id)
    except SpotifyNotFound:
        raise UnknownChoiceError() from None

    queries: list[str] = []
    if seed.artists:
        first_artist = seed.artists[0]
        queries.append(field_query("artist", first_artist.name))
        try:
            genres = (await spotify.get_artist(first_artist.id)).genres
        except SpotifyNotFound:
            genres = []
        queries.extend(field_query("genre", genre) for genre in genres[:SEED_GENRES])

    others = await search_tracks(spotify=spotify, queries=queries, target_count=count)
    tracks = [seed, *(track for track in others if track.id != seed.id)][:count]
    return tracks, f"Inspired by {seed.name}"


def _display(slug: str) -> str:
    return slug.replace("-", " ").title()
