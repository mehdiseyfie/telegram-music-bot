"""Playlists of music similar to an artist or a track.

Development Mode closed every Spotify endpoint that knows about similarity
(related artists, recommendations, audio features, artist genres), so:

1. The seed is found on Deezer by ISRC -- the same recording on both services,
   so a namesake cannot be picked up by mistake.
2. Deezer's related artists are the graph. Their own related lists say how
   much the graph agrees (does the relation hold both ways? do the seed's
   other neighbours list them too?) and add artists they share.
3. Each related artist is found on Spotify by name and confirmed against
   Deezer (shared song titles, or a shared ISRC); its tracks are candidates.
4. ReccoBeats gives audio features for the seed and every candidate.
5. The gathered `CandidatePool` is ranked (`ranking.py`, no network) and the
   playlist picked (`selection.py`).

Every source is optional: without Deezer there is no graph and the playlist is
the seed artist's share only; without ReccoBeats the score uses graph and
style. Short results are returned as they are, never padded.

Gathering stops at `SIMILAR_BUILD_BUDGET_SECONDS`; what was found by then is used.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import Counter
from collections.abc import Awaitable, Sequence
from dataclasses import dataclass

from pydantic import TypeAdapter, ValidationError

from app.core.cache import MISSING, CacheBackend, read_json, write_json
from app.core.config import settings
from app.integrations.deezer import DeezerClient
from app.integrations.errors import IntegrationError
from app.integrations.reccobeats import AudioFeatures, ReccoBeatsClient
from app.integrations.spotify import (
    SEARCH_PAGE_LIMIT,
    SpotifyClient,
    SpotifyError,
    SpotifyRateLimited,
    Track,
)

from ..sources import field_query
from .pool import ArtistNode, CandidatePool
from .ranking import rank
from .scoring import MUTUAL_SATURATION, graph_score, graph_support, node_graph
from .selection import normalize_name, normalize_title, seed_artist_cap

logger = logging.getLogger(__name__)

# How far the graph reaches: Deezer's related artists and the artists their own
# related lists share, the closest MAX_ARTISTS of them. A shared artist scores
# at most SECOND_HOP_FACTOR of its closest parent.
SECOND_HOP_FACTOR = 0.6
MAX_ARTISTS = 20
# Spotify tracks fetched per related artist, and for the seed artist at least.
ARTIST_POOL = 10
MIN_SEED_POOL = 10
# Pages of `artist:"X"` search read for one artist's pool. Spotify requests are
# the scarce resource in Development Mode: a build must stay well under its
# rate limit, or every user of the bot waits out the penalty.
MAX_ARTIST_PAGES = 2
MAX_SEED_PAGES = 4
# Albums whose Deezer genres describe an artist's style.
GENRE_ALBUMS = 2
# A Spotify artist is the Deezer one if this many song titles match...
TITLE_MATCHES = 2
# ...or if one of this many of its tracks has an ISRC Deezer credits to them.
ISRC_CHECKS = 2
# Seed-artist tracks whose ISRC is looked up on Deezer to find the seed there.
SEED_ISRC_CHECKS = 3
# Time kept back from gathering for the audio features.
FEATURES_RESERVE_SECONDS = 15.0

DAY = 24 * 60 * 60
ARTIST_MAP_TTL = 7 * DAY
ARTIST_MISS_TTL = DAY
ARTIST_TRACKS_TTL = DAY

_tracks = TypeAdapter(list[Track])


@dataclass(frozen=True, slots=True)
class SimilaritySources:
    """The optional data sources, created once at startup."""

    deezer: DeezerClient
    reccobeats: ReccoBeatsClient
    cache: CacheBackend

    async def close(self) -> None:
        await self.deezer.close()
        await self.reccobeats.close()


async def similar_to_track(
    *, spotify: SpotifyClient, sources: SimilaritySources, seed: Track, count: int
) -> list[Track]:
    """The seed first, then up to `count - 1` tracks like it."""
    if not seed.artists:
        return [seed]
    artist = seed.artists[0]
    pool = await gather_pool(
        spotify=spotify,
        sources=sources,
        seed_artist_id=artist.id,
        seed_artist_name=artist.name,
        seed_track=seed,
        count=count,
    )
    return _ranked(pool, count)


async def similar_to_artist(
    *,
    spotify: SpotifyClient,
    sources: SimilaritySources,
    artist_id: str,
    artist_name: str,
    count: int,
) -> list[Track]:
    """Up to `count` tracks like the artist's, a few of them the artist's own."""
    pool = await gather_pool(
        spotify=spotify,
        sources=sources,
        seed_artist_id=artist_id,
        seed_artist_name=artist_name,
        seed_track=None,
        count=count,
    )
    return _ranked(pool, count)


async def gather_pool(
    *,
    spotify: SpotifyClient,
    sources: SimilaritySources,
    seed_artist_id: str,
    seed_artist_name: str,
    seed_track: Track | None,
    count: int,
) -> CandidatePool:
    """Everything the ranking needs, from the network, within the time budget."""
    build = _Build(spotify=spotify, sources=sources, count=count)
    return await build.gather(
        seed_artist_id=seed_artist_id, seed_artist_name=seed_artist_name, seed_track=seed_track
    )


def _ranked(pool: CandidatePool, count: int) -> list[Track]:
    tracks = rank(pool, count)
    logger.info(
        "similar to %s: %s related artists, %s with tracks, %s with features, %s chosen",
        pool.seed_artist_name,
        len(pool.nodes),
        sum(1 for n in pool.nodes if n.tracks),
        len(pool.features),
        len(tracks),
    )
    return tracks


class _Build:
    def __init__(self, *, spotify: SpotifyClient, sources: SimilaritySources, count: int) -> None:
        self.spotify = spotify
        self.deezer = sources.deezer
        self.reccobeats = sources.reccobeats
        self.cache = sources.cache
        self.count = count
        self._spotify_slots = asyncio.Semaphore(settings.SIMILAR_SPOTIFY_CONCURRENCY)
        self._pages: dict[tuple[str, int], list[Track]] = {}
        loop = asyncio.get_running_loop()
        self._deadline = loop.time() + settings.SIMILAR_BUILD_BUDGET_SECONDS

    def _remaining(self) -> float:
        return self._deadline - asyncio.get_running_loop().time()

    async def gather(
        self, *, seed_artist_id: str, seed_artist_name: str, seed_track: Track | None
    ) -> CandidatePool:
        # The seed artist's own tracks: never fail the build over a missing page.
        seed_pool = max(MIN_SEED_POOL, 2 * seed_artist_cap(self.count))
        seed_tracks = [
            t
            for t in await self._artist_tracks(
                seed_artist_id, seed_artist_name, seed_pool, max_pages=MAX_SEED_PAGES
            )
            if seed_track is None or t.id != seed_track.id
        ]

        seed_deezer_id = await self._seed_on_deezer(
            seed_artist_name, [seed_track, *seed_tracks] if seed_track else seed_tracks
        )
        seed_genres: frozenset[str] = frozenset()
        nodes: list[ArtistNode] = []
        if seed_deezer_id is not None:
            seed_genres, _ = await self._genres_and_titles(seed_deezer_id)
            nodes = await self._graph(seed_deezer_id)
        await self._gather(nodes)

        pool = CandidatePool(
            seed_artist_id=seed_artist_id,
            seed_artist_name=seed_artist_name,
            seed_track=seed_track,
            seed_tracks=seed_tracks,
            seed_genres=sorted(seed_genres),
            nodes=nodes,
        )
        pool.features = await self._features([t.id for t in pool.all_tracks()])
        return pool

    # --- the graph ----------------------------------------------------------

    async def _seed_on_deezer(self, name: str, tracks: Sequence[Track]) -> int | None:
        """The seed artist's Deezer id, through the ISRCs of its Spotify tracks."""
        wanted = normalize_name(name)
        fallback: int | None = None
        for track in [t for t in tracks if t.isrc][:SEED_ISRC_CHECKS]:
            assert track.isrc is not None
            found = await _optional(self.deezer.track_by_isrc(track.isrc))
            if found is None:
                continue
            credited = [found.artist, *found.contributors]
            match = next((a for a in credited if normalize_name(a.name) == wanted), None)
            if match is not None:
                return match.id
            # The same recording, but the name is spelled differently on Deezer
            # (or the seed is a collaboration credited to someone else first).
            fallback = fallback or found.artist.id
        if fallback is None:
            logger.info("no Deezer match for %s; no similar artists", name)
        return fallback

    async def _graph(self, seed_deezer_id: int) -> list[ArtistNode]:
        """The seed's related artists, scored by rank and by how much their own
        related lists agree, plus the artists those lists share."""
        related = await _optional(self.deezer.related_artists(seed_deezer_id)) or []
        first = {a.id for a in related}
        theirs = await asyncio.gather(
            *(_optional(self.deezer.related_artists(a.id)) for a in related)
        )

        nodes: list[ArtistNode] = []
        listed: Counter[int] = Counter()
        parent: dict[int, float] = {}
        names: dict[int, str] = {}
        for i, (artist, their_related) in enumerate(zip(related, theirs, strict=True)):
            their_ids = {a.id for a in their_related or []}
            support = graph_support(
                reciprocal=seed_deezer_id in their_ids, mutual=len(their_ids & first)
            )
            graph = node_graph(graph_score(i, len(related)), support)
            nodes.append(
                ArtistNode(deezer_id=artist.id, name=artist.name, graph=graph, support=support)
            )
            for other in their_related or []:
                if other.id in first or other.id == seed_deezer_id:
                    continue
                listed[other.id] += 1
                parent[other.id] = max(parent.get(other.id, 0.0), graph)
                names[other.id] = other.name

        for artist_id, times in listed.items():
            support = min(1.0, times / MUTUAL_SATURATION)
            graph = SECOND_HOP_FACTOR * parent[artist_id] * (0.5 + 0.5 * support)
            nodes.append(
                ArtistNode(
                    deezer_id=artist_id, name=names[artist_id], graph=graph, support=support, hop=2
                )
            )
        nodes.sort(key=lambda n: n.graph, reverse=True)
        return nodes[:MAX_ARTISTS]

    async def _gather(self, nodes: list[ArtistNode]) -> None:
        """Fill in every node's genres and Spotify tracks, closest first, until
        the budget runs out."""
        if not nodes:
            return
        tasks = [asyncio.create_task(self._fill(node)) for node in nodes]
        timeout = max(0.0, self._remaining() - FEATURES_RESERVE_SECONDS)
        done, pending = await asyncio.wait(tasks, timeout=timeout)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            logger.warning("similarity budget ran out with %s artists left", len(pending))
        for task in done:
            if not task.cancelled() and (exc := task.exception()) is not None:
                logger.warning("skipping a related artist", exc_info=exc)

    async def _fill(self, node: ArtistNode) -> None:
        genres, titles = await self._genres_and_titles(node.deezer_id)
        node.genres = sorted(genres)
        try:
            spotify_id = await self._spotify_artist(node, titles)
            if spotify_id is not None:
                node.tracks = await self._artist_tracks(
                    spotify_id, node.name, ARTIST_POOL, max_pages=MAX_ARTIST_PAGES
                )
            logger.debug(
                "%s: genres %s, Spotify %s, %s tracks",
                node.name,
                sorted(node.genres),
                spotify_id,
                len(node.tracks),
            )
        except SpotifyRateLimited:
            # The client sends nothing more until the limit has passed, so the
            # remaining artists fail fast too; the build keeps what it has.
            logger.warning("Spotify rate limit while looking up %s; skipping it", node.name)
        except SpotifyError:
            logger.warning("Spotify failed for %s; skipping it", node.name, exc_info=True)

    async def _genres_and_titles(self, deezer_id: int) -> tuple[frozenset[str], set[str]]:
        top = await _optional(self.deezer.artist_top_tracks(deezer_id)) or []
        album_ids = list(dict.fromkeys(t.album.id for t in top if t.album))[:GENRE_ALBUMS]
        genres: set[str] = set()
        for album_id in album_ids:
            genres.update(await _optional(self.deezer.album_genres(album_id)) or [])
        return frozenset(genres), {normalize_title(t.title) for t in top}

    async def _spotify_artist(self, node: ArtistNode, deezer_titles: set[str]) -> str | None:
        """The Spotify id of a Deezer artist, confirmed so a namesake is not taken."""
        key = f"similarity:spotify-artist:{node.deezer_id}"
        cached = await read_json(self.cache, key)
        if cached is not MISSING:
            return cached if isinstance(cached, str) else None

        page = await self._search(field_query("artist", node.name), 0)
        wanted = normalize_name(node.name)
        by_artist: dict[str, list[Track]] = {}
        for track in page:
            for artist in track.artists:
                if normalize_name(artist.name) == wanted:
                    by_artist.setdefault(artist.id, []).append(track)

        found: str | None = None
        for artist_id, tracks in by_artist.items():
            if await self._same_artist(node.deezer_id, tracks, deezer_titles):
                found = artist_id
                break
        expire = ARTIST_MAP_TTL if found else ARTIST_MISS_TTL
        await write_json(self.cache, key, found, expire=expire)
        return found

    async def _same_artist(
        self, deezer_id: int, tracks: Sequence[Track], deezer_titles: set[str]
    ) -> bool:
        titles = {normalize_title(t.name) for t in tracks}
        if len(titles & deezer_titles) >= min(TITLE_MATCHES, len(deezer_titles)) > 0:
            return True
        for track in [t for t in tracks if t.isrc][:ISRC_CHECKS]:
            assert track.isrc is not None
            found = await _optional(self.deezer.track_by_isrc(track.isrc))
            if found is not None and deezer_id in found.artist_ids:
                return True
        return False

    # --- Spotify ------------------------------------------------------------

    async def _artist_tracks(
        self, artist_id: str, name: str, pool: int, *, max_pages: int
    ) -> list[Track]:
        """Up to `pool` Spotify tracks credited to this artist (not a namesake)."""
        key = f"similarity:artist-tracks:{artist_id}:{pool}"
        cached = await read_json(self.cache, key)
        if cached is not MISSING:
            with contextlib.suppress(ValidationError):
                return _tracks.validate_python(cached)

        query = field_query("artist", name)
        tracks: dict[str, Track] = {}
        for page_number in range(max_pages):
            page = await self._search(query, page_number * SEARCH_PAGE_LIMIT)
            new = [t for t in page if artist_id in t.artist_ids and t.id not in tracks]
            tracks.update((t.id, t) for t in new)
            if not page or len(tracks) >= pool:
                break
        result = list(tracks.values())[:pool]
        await write_json(
            self.cache, key, [t.model_dump(mode="json") for t in result], expire=ARTIST_TRACKS_TTL
        )
        return result

    async def _search(self, query: str, offset: int) -> list[Track]:
        """One search page, read once per build: the page that identified an
        artist is also the first page of its tracks."""
        if (query, offset) not in self._pages:
            async with self._spotify_slots:
                page = await self.spotify.search_tracks(
                    query, limit=SEARCH_PAGE_LIMIT, offset=offset
                )
            self._pages[query, offset] = page.items
        return self._pages[query, offset]

    # --- audio --------------------------------------------------------------

    async def _features(self, track_ids: list[str]) -> dict[str, AudioFeatures]:
        timeout = max(FEATURES_RESERVE_SECONDS, self._remaining())
        try:
            async with asyncio.timeout(timeout):
                return await self.reccobeats.audio_features(track_ids)
        except (IntegrationError, TimeoutError):
            logger.warning("no audio features; scoring without them", exc_info=True)
            return {}


async def _optional[T](call: Awaitable[T]) -> T | None:
    """An optional source's answer, or None when it fails."""
    try:
        return await call
    except IntegrationError as exc:
        logger.warning("an optional music-data source failed: %s", exc)
        return None
