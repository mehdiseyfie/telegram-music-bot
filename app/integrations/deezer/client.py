"""Deezer's public API, as the similarity builder uses it: the related-artists
graph, an artist's top tracks, an album's genres, and a track by ISRC (which is
how a Spotify track or artist is matched to its Deezer twin without trusting
names). Checked live on 2026-12-11: related artists come back for Persian
artists with small catalogs too (Hichkas, Shamrain), and `bpm` is often 0.

Every answer is cached: these change slowly, and the bot's network is slow.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

import httpx
from pydantic import TypeAdapter, ValidationError

from app.core.cache import MISSING, CacheBackend, read_json, write_json
from app.integrations.http import DEFAULT_TIMEOUT, ErrorTypes, RequestPacer, get_json

from .exceptions import DeezerError, DeezerNotFound, DeezerUnavailable
from .schemas import DeezerArtist, DeezerTrack

logger = logging.getLogger(__name__)

API_BASE_URL = "https://api.deezer.com/"
RELATED_LIMIT = 20
TOP_LIMIT = 10

ISRC = re.compile(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}")

# Deezer reports most failures as HTTP 200 with an error object in the body.
NOT_FOUND_CODE = 800
BUSY_CODES = frozenset({4, 700})  # quota exceeded, service busy
BUSY_RETRY_DELAY = 1.0

# Deezer allows about 50 requests per 5 s per IP; over it, its CDN answers 403
# "Access Denied" to everything for a while (seen live on 2026-12-11).
PACE_REQUESTS = 25
PACE_SECONDS = 5.0
# After a 403, Deezer is left alone this long: asking again only extends the block.
BLOCKED_PAUSE_SECONDS = 10 * 60

DAY = 24 * 60 * 60
GRAPH_TTL = 7 * DAY
TRACK_TTL = 30 * DAY
MISS_TTL = 3 * DAY

_ERRORS = ErrorTypes(error=DeezerError, unavailable=DeezerUnavailable, not_found=DeezerNotFound)
_artists = TypeAdapter(list[DeezerArtist])
_tracks = TypeAdapter(list[DeezerTrack])
_track: TypeAdapter[DeezerTrack | None] = TypeAdapter(DeezerTrack | None)  # type: ignore[arg-type]
_genres = TypeAdapter(list[str])


@runtime_checkable
class DeezerClient(Protocol):
    async def track_by_isrc(self, isrc: str) -> DeezerTrack | None: ...

    async def related_artists(
        self, artist_id: int, *, limit: int = RELATED_LIMIT
    ) -> list[DeezerArtist]: ...

    async def artist_top_tracks(
        self, artist_id: int, *, limit: int = TOP_LIMIT
    ) -> list[DeezerTrack]: ...

    async def album_genres(self, album_id: int) -> list[str]: ...

    async def close(self) -> None: ...


class HttpxDeezerClient:
    def __init__(
        self,
        *,
        cache: CacheBackend | None = None,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=API_BASE_URL, timeout=DEFAULT_TIMEOUT, proxy=proxy, transport=transport
        )
        self._cache = cache
        self._sleep = sleep
        self._clock = clock
        self._pacer = RequestPacer(rate=PACE_REQUESTS, per=PACE_SECONDS, clock=clock, sleep=sleep)
        self._blocked_until = 0.0

    async def track_by_isrc(self, isrc: str) -> DeezerTrack | None:
        """The Deezer track with this ISRC, or None when Deezer has none."""
        isrc = isrc.strip().upper()
        if not ISRC.fullmatch(isrc):
            return None

        async def fetch() -> Any:
            try:
                data = await self._get(f"track/isrc:{isrc}")
            except DeezerNotFound:
                return None
            return DeezerTrack.model_validate(data).model_dump(mode="json")

        raw = await self._cached(f"deezer:isrc:{isrc}", fetch, ttl=TRACK_TTL, miss_ttl=MISS_TTL)
        return self._parse(_track, raw)

    async def related_artists(
        self, artist_id: int, *, limit: int = RELATED_LIMIT
    ) -> list[DeezerArtist]:
        async def fetch() -> Any:
            data = await self._get(f"artist/{int(artist_id)}/related", limit=limit)
            return _dump_list(DeezerArtist, data)

        raw = await self._cached(f"deezer:related:{int(artist_id)}:{limit}", fetch, ttl=GRAPH_TTL)
        return self._parse(_artists, raw) or []

    async def artist_top_tracks(
        self, artist_id: int, *, limit: int = TOP_LIMIT
    ) -> list[DeezerTrack]:
        async def fetch() -> Any:
            data = await self._get(f"artist/{int(artist_id)}/top", limit=limit)
            return _dump_list(DeezerTrack, data)

        raw = await self._cached(f"deezer:top:{int(artist_id)}:{limit}", fetch, ttl=GRAPH_TTL)
        return self._parse(_tracks, raw) or []

    async def album_genres(self, album_id: int) -> list[str]:
        async def fetch() -> Any:
            data = await self._get(f"album/{int(album_id)}")
            genres = (data.get("genres") or {}).get("data") or []
            return [g["name"] for g in genres if isinstance(g, dict) and g.get("name")]

        raw = await self._cached(f"deezer:album-genres:{int(album_id)}", fetch, ttl=TRACK_TTL)
        return self._parse(_genres, raw) or []

    async def close(self) -> None:
        await self._http.aclose()

    # --- plumbing -----------------------------------------------------------

    async def _get(self, path: str, **params: str | int) -> dict[str, Any]:
        if self._clock() < self._blocked_until:
            raise DeezerUnavailable(f"GET {path}: skipped, Deezer blocked this IP recently")
        for attempt in range(2):
            try:
                body = await get_json(
                    self._http,
                    path,
                    params=params or None,
                    errors=_ERRORS,
                    sleep=self._sleep,
                    pacer=self._pacer,
                )
            except DeezerError as exc:
                if exc.status != 403:
                    raise
                self._blocked_until = self._clock() + BLOCKED_PAUSE_SECONDS
                logger.warning("Deezer answered 403; pausing it for %ss", BLOCKED_PAUSE_SECONDS)
                raise DeezerUnavailable(f"GET {path}: blocked (403)", status=403) from exc
            if not isinstance(body, dict):
                raise DeezerError(f"GET {path}: unexpected response")
            error = body.get("error")
            if not error:
                return body
            code = error.get("code") if isinstance(error, dict) else None
            if code == NOT_FOUND_CODE:
                raise DeezerNotFound(f"GET {path}: no data")
            if code in BUSY_CODES:
                if attempt == 0:
                    await self._sleep(BUSY_RETRY_DELAY)
                    continue
                raise DeezerUnavailable(f"GET {path}: busy (code {code})")
            raise DeezerError(f"GET {path}: error code {code}")
        raise AssertionError("unreachable")  # pragma: no cover

    async def _cached(
        self,
        key: str,
        fetch: Callable[[], Awaitable[Any]],
        *,
        ttl: int,
        miss_ttl: int | None = None,
    ) -> Any:
        if self._cache is not None:
            hit = await read_json(self._cache, key)
            if hit is not MISSING:
                return hit
        value = await fetch()
        if self._cache is not None:
            expire = miss_ttl if value is None and miss_ttl is not None else ttl
            await write_json(self._cache, key, value, expire=expire)
        return value

    @staticmethod
    def _parse[T](adapter: TypeAdapter[T], raw: Any) -> T | None:
        try:
            return adapter.validate_python(raw)
        except ValidationError:
            logger.warning("Deezer data does not parse; treating it as missing")
            return None


def _dump_list(model: type[DeezerArtist] | type[DeezerTrack], data: dict[str, Any]) -> list[Any]:
    """The items of a list answer that parse; one malformed item costs only itself."""
    items = []
    for raw in data.get("data") or []:
        try:
            items.append(model.model_validate(raw).model_dump(mode="json"))
        except ValidationError:
            logger.warning("skipping a Deezer %s that does not parse", model.__name__)
    return items
