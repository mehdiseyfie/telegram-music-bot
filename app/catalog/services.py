"""Finding the tracks for a playlist.

Development Mode leaves /search as the only way to discover tracks, capped at
10 results per request, so a 100-track playlist is ten or more searches. They
run one page at a time, round-robin over the queries, and stop as soon as
there are enough distinct tracks.

Spotify's paging metadata cannot be trusted here. Checked live on 2026-12-01:
`artist:"Radiohead"` answers its first six pages with five tracks each, `next:
null` and `total: 5`, then keeps going with full pages past offset 150. So a
query ends only when a page comes back empty, or when a few pages in a row add
nothing new.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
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
from .sources import SourceType, display_name, field_query, genre_queries, mood_queries

logger = logging.getLogger(__name__)

# Spotify rejects a search whose offset + limit goes past this.
SEARCH_MAX_OFFSET = 1000
# How many of the seed artist's genres a track-based playlist searches.
SEED_GENRES = 2
# A query is dropped after this many pages in a row with no new track.
BARREN_PAGES_LIMIT = 3


@dataclass(frozen=True, slots=True)
class SearchQuery:
    text: str
    # Keep only tracks credited to this artist: `artist:"Kensington"` also
    # matches Isabella Kensington, Kensington Prairie and the like.
    artist_id: str | None = None

    def keeps(self, track: Track) -> bool:
        return self.artist_id is None or any(a.id == self.artist_id for a in track.artists)


@dataclass(frozen=True, slots=True)
class TrackSelection:
    tracks: list[Track]
    # The playlist's name on Spotify, without the track count. English on
    # purpose: it is shown on Spotify, to anyone the user shares it with.
    title: str


async def search_tracks(
    *, spotify: SpotifyClient, queries: Sequence[str | SearchQuery], target_count: int
) -> list[Track]:
    """Up to `target_count` distinct tracks for `queries`.

    Takes one page from each query in turn, so a mood or a seed track mixes its
    sources instead of exhausting the first one. Returns fewer tracks when the
    queries run out of results.
    """
    tracks: list[Track] = []
    seen: set[str] = set()
    # The queries that may still have results: query -> (next offset, barren pages so far)
    pending = {(q if isinstance(q, SearchQuery) else SearchQuery(q)): (0, 0) for q in queries}

    while pending and len(tracks) < target_count:
        for query in list(pending):
            offset, barren = pending[query]
            page = await spotify.search_tracks(query.text, limit=SEARCH_PAGE_LIMIT, offset=offset)
            added = 0
            for track in page.items:
                if track.id in seen or not query.keeps(track):
                    continue
                seen.add(track.id)
                tracks.append(track)
                added += 1
                if len(tracks) == target_count:
                    return tracks

            offset += SEARCH_PAGE_LIMIT
            barren = 0 if added else barren + 1
            if (
                not page.items
                or barren >= BARREN_PAGES_LIMIT
                or offset + SEARCH_PAGE_LIMIT > SEARCH_MAX_OFFSET
            ):
                del pending[query]
            else:
                pending[query] = (offset, barren)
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
            title = f"{display_name(source_value)} Genre Playlist"

        case SourceType.MOOD:
            try:
                mood = Mood(source_value)
            except ValueError:
                raise UnknownChoiceError() from None
            tracks = await search_tracks(
                spotify=spotify, queries=mood_queries(mood), target_count=count
            )
            title = f"{display_name(mood.value)} Mood Playlist"

        case SourceType.ARTIST:
            try:
                artist = await spotify.get_artist(source_value)
            except SpotifyNotFound:
                raise UnknownChoiceError() from None
            query = SearchQuery(field_query("artist", artist.name), artist_id=artist.id)
            tracks = await search_tracks(spotify=spotify, queries=[query], target_count=count)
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

    queries: list[str | SearchQuery] = []
    if seed.artists:
        first_artist = seed.artists[0]
        queries.append(SearchQuery(field_query("artist", first_artist.name), first_artist.id))
        try:
            genres = (await spotify.get_artist(first_artist.id)).genres
        except SpotifyNotFound:
            genres = []
        queries.extend(field_query("genre", genre) for genre in genres[:SEED_GENRES])

    others = await search_tracks(spotify=spotify, queries=queries, target_count=count)
    tracks = [seed, *(track for track in others if track.id != seed.id)][:count]
    return tracks, f"Inspired by {seed.name}"
