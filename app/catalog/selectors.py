"""Reads for inline mode: "find me a song / an artist called ...".

Inline queries arrive as the user types, so the same few queries repeat; each
result list is cached for an hour. The cache key is a hash of the normalised
query, which keeps keys short and free of whatever characters a user typed.
A cache failure is a miss, never an error.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable

from pydantic import TypeAdapter, ValidationError

from app.core.cache import CacheBackend
from app.integrations.spotify import SpotifyClient
from app.integrations.spotify.schemas import Artist, Page, SpotifyModel, Track

logger = logging.getLogger(__name__)

INLINE_RESULTS = 10
INLINE_CACHE_TTL = 3600  # seconds
INLINE_CACHE_NAMESPACE = "spotify_search"


async def search_tracks_for_inline(
    *, spotify: SpotifyClient, cache: CacheBackend, query: str
) -> list[Track]:
    return await _cached_search(
        cache=cache,
        kind="track",
        query=query,
        model=Track,
        fetch=lambda q: spotify.search_tracks(q, limit=INLINE_RESULTS),
    )


async def search_artists_for_inline(
    *, spotify: SpotifyClient, cache: CacheBackend, query: str
) -> list[Artist]:
    return await _cached_search(
        cache=cache,
        kind="artist",
        query=query,
        model=Artist,
        fetch=lambda q: spotify.search_artists(q, limit=INLINE_RESULTS),
    )


def inline_cache_key(kind: str, query: str) -> str:
    digest = hashlib.sha256(normalise(query).encode("utf-8")).hexdigest()[:32]
    return f"{INLINE_CACHE_NAMESPACE}:{kind}:{digest}"


def normalise(query: str) -> str:
    return " ".join(query.split()).casefold()


async def _cached_search[ItemT: SpotifyModel](
    *,
    cache: CacheBackend,
    kind: str,
    query: str,
    model: type[ItemT],
    fetch: Callable[[str], Awaitable[Page[ItemT]]],
) -> list[ItemT]:
    query = " ".join(query.split())
    if not query:
        return []

    key = inline_cache_key(kind, query)
    adapter = TypeAdapter(list[model])  # type: ignore[valid-type]
    try:
        raw = await cache.get(key)
    except Exception:
        logger.warning("inline search cache read failed", exc_info=True)
        raw = None
    if raw is not None:
        try:
            return adapter.validate_json(raw)
        except ValidationError:
            logger.warning("discarding an unreadable inline search cache entry")

    items = (await fetch(query)).items
    try:
        payload = json.dumps([item.model_dump(mode="json") for item in items])
        await cache.set(key, payload, expire=INLINE_CACHE_TTL)
    except Exception:
        logger.warning("inline search cache write failed", exc_info=True)
    return items
