"""ReccoBeats: audio features for Spotify track ids, which Development Mode no
longer gives the bot. Its recommendations are not used: checked live on
2026-12-11, they had nothing to do with the seed.

A track ReccoBeats does not know is left out of the answer, not an error.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Protocol, runtime_checkable

import httpx
from pydantic import ValidationError

from app.core.cache import MISSING, CacheBackend, read_json, write_json
from app.integrations.http import DEFAULT_TIMEOUT, ErrorTypes, get_json

from .exceptions import ReccoBeatsError, ReccoBeatsNotFound, ReccoBeatsUnavailable
from .schemas import AudioFeatures, AudioFeaturesItem

logger = logging.getLogger(__name__)

API_BASE_URL = "https://api.reccobeats.com/v1/"
# Ids per request.
BATCH_SIZE = 40

DAY = 24 * 60 * 60
FEATURES_TTL = 30 * DAY
# A track it does not know yet may be analysed later.
MISS_TTL = DAY

_ERRORS = ErrorTypes(
    error=ReccoBeatsError, unavailable=ReccoBeatsUnavailable, not_found=ReccoBeatsNotFound
)


@runtime_checkable
class ReccoBeatsClient(Protocol):
    async def audio_features(self, spotify_ids: Sequence[str]) -> dict[str, AudioFeatures]: ...

    async def close(self) -> None: ...


class HttpxReccoBeatsClient:
    def __init__(
        self,
        *,
        cache: CacheBackend | None = None,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=API_BASE_URL, timeout=DEFAULT_TIMEOUT, proxy=proxy, transport=transport
        )
        self._cache = cache
        self._sleep = sleep

    async def audio_features(self, spotify_ids: Sequence[str]) -> dict[str, AudioFeatures]:
        """Features by Spotify track id, for the ids ReccoBeats knows."""
        found: dict[str, AudioFeatures] = {}
        wanted = list(dict.fromkeys(spotify_ids))
        missing: list[str] = []
        for track_id in wanted:
            cached = await self._read(track_id)
            if cached is MISSING:
                missing.append(track_id)
            elif cached is not None:
                found[track_id] = cached

        for batch in itertools.batched(missing, BATCH_SIZE):
            data = await get_json(
                self._http,
                "audio-features",
                params={"ids": ",".join(batch)},
                errors=_ERRORS,
                sleep=self._sleep,
            )
            fetched = _parse_content(data)
            for track_id in batch:
                features = fetched.get(track_id)
                if features is not None:
                    found[track_id] = features
                await self._write(track_id, features)
        return found

    async def close(self) -> None:
        await self._http.aclose()

    async def _read(self, track_id: str) -> Any:
        if self._cache is None:
            return MISSING
        raw = await read_json(self._cache, _key(track_id))
        if raw is MISSING or raw is None:
            return raw
        try:
            return AudioFeatures.model_validate(raw)
        except ValidationError:
            return MISSING

    async def _write(self, track_id: str, features: AudioFeatures | None) -> None:
        if self._cache is None:
            return
        if features is None:
            await write_json(self._cache, _key(track_id), None, expire=MISS_TTL)
        else:
            await write_json(
                self._cache, _key(track_id), features.model_dump(mode="json"), expire=FEATURES_TTL
            )


def _key(track_id: str) -> str:
    return f"reccobeats:features:{track_id}"


def _parse_content(data: Any) -> dict[str, AudioFeatures]:
    content = data.get("content") if isinstance(data, dict) else None
    result: dict[str, AudioFeatures] = {}
    for raw in content or []:
        try:
            item = AudioFeaturesItem.model_validate(raw)
        except ValidationError:
            logger.warning("skipping ReccoBeats features that do not parse")
            continue
        if item.spotify_id:
            result[item.spotify_id] = item.features()
    return result
