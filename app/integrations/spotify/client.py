"""The Spotify Web API, as the bot uses it.

Everything else in the app depends on the `SpotifyClient` protocol, never on
`HttpxSpotifyClient` or on httpx: the one client is created at startup and
handed out through the dispatcher (`dp["spotify"]`), and tests put
`tests/fakes/spotify.FakeSpotify` in its place.

Only the endpoints the bot needs, and only ones Development Mode still allows
(docs/REVIEW.md #2): search, one track, one artist, create a playlist on the bot's
account, add items to it.

Failure policy (the lesson of docs/REVIEW.md #19):
- 401: the access token expired early or was revoked -- refresh once, retry once.
- 429: wait out a short `Retry-After` once; a longer one is the caller's
  problem (`SpotifyRateLimited`), not a reason to stall the update.
- 5xx and network errors: retried with backoff for GETs only. A POST may have
  taken effect before the failure, and creating a second playlist is worse
  than reporting the first attempt failed.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Protocol, runtime_checkable
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from .auth import RefreshTokenAuth
from .exceptions import (
    SpotifyAuthError,
    SpotifyError,
    SpotifyNotFound,
    SpotifyRateLimited,
    SpotifyUnavailable,
)
from .schemas import Artist, Page, SpotifyModel, SpotifyPlaylist, Track

logger = logging.getLogger(__name__)

API_BASE_URL = "https://api.spotify.com/v1/"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)

# Development Mode caps search at 10 results per request.
SEARCH_PAGE_LIMIT = 10
# POST /playlists/{id}/items takes at most 100 URIs per request.
PLAYLIST_ADD_LIMIT = 100

MAX_INLINE_RETRY_AFTER = 5  # seconds worth waiting for inside one request
GET_RETRY_DELAYS = (0.5, 1.5)  # seconds before the 2nd and 3rd attempt


@runtime_checkable
class SpotifyClient(Protocol):
    async def search_tracks(
        self, query: str, *, limit: int = SEARCH_PAGE_LIMIT, offset: int = 0
    ) -> Page[Track]: ...

    async def search_artists(
        self, query: str, *, limit: int = SEARCH_PAGE_LIMIT
    ) -> Page[Artist]: ...

    async def get_track(self, track_id: str) -> Track: ...

    async def get_artist(self, artist_id: str) -> Artist: ...

    async def create_playlist(
        self, *, name: str, description: str, public: bool = True
    ) -> SpotifyPlaylist: ...

    async def add_playlist_items(self, playlist_id: str, uris: Sequence[str]) -> None: ...

    async def close(self) -> None: ...


class HttpxSpotifyClient:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        proxy: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=API_BASE_URL, timeout=TIMEOUT, proxy=proxy, transport=transport
        )
        self._auth = RefreshTokenAuth(
            http=self._http,
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
        )
        self._sleep = sleep

    # --- endpoints ----------------------------------------------------------

    async def search_tracks(
        self, query: str, *, limit: int = SEARCH_PAGE_LIMIT, offset: int = 0
    ) -> Page[Track]:
        data = await self._request(
            "GET", "search", params={"q": query, "type": "track", "limit": limit, "offset": offset}
        )
        return _page(Track, data.get("tracks"))

    async def search_artists(self, query: str, *, limit: int = SEARCH_PAGE_LIMIT) -> Page[Artist]:
        data = await self._request(
            "GET", "search", params={"q": query, "type": "artist", "limit": limit}
        )
        return _page(Artist, data.get("artists"))

    async def get_track(self, track_id: str) -> Track:
        data = await self._request("GET", f"tracks/{_path_id(track_id)}")
        return Track.model_validate(data)

    async def get_artist(self, artist_id: str) -> Artist:
        data = await self._request("GET", f"artists/{_path_id(artist_id)}")
        return Artist.model_validate(data)

    async def create_playlist(
        self, *, name: str, description: str, public: bool = True
    ) -> SpotifyPlaylist:
        # POST /me/playlists: Development Mode no longer allows POST /users/{id}/playlists.
        data = await self._request(
            "POST",
            "me/playlists",
            json={"name": name, "description": description, "public": public},
        )
        return SpotifyPlaylist.model_validate(data)

    async def add_playlist_items(self, playlist_id: str, uris: Sequence[str]) -> None:
        for chunk in itertools.batched(uris, PLAYLIST_ADD_LIMIT):
            await self._request(
                "POST", f"playlists/{_path_id(playlist_id)}/items", json={"uris": list(chunk)}
            )

    async def close(self) -> None:
        await self._http.aclose()

    # --- transport ----------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        retryable = method == "GET"
        failed_attempts = 0
        refreshed = False
        waited_for_rate_limit = False

        while True:
            token = await self._auth.access_token()
            try:
                response = await self._http.request(
                    method,
                    path,
                    params=params,
                    json=json,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.TransportError as exc:
                if retryable and failed_attempts < len(GET_RETRY_DELAYS):
                    await self._sleep(GET_RETRY_DELAYS[failed_attempts])
                    failed_attempts += 1
                    continue
                raise SpotifyUnavailable(f"{method} {path}: {exc!r}") from exc

            status = response.status_code
            if status == 401:
                if not refreshed:
                    self._auth.invalidate(token)
                    refreshed = True
                    continue
                raise SpotifyAuthError(f"{method} {path}: access token rejected", status=401)

            if status == 429:
                retry_after = _retry_after(response)
                if not waited_for_rate_limit and retry_after <= MAX_INLINE_RETRY_AFTER:
                    waited_for_rate_limit = True
                    await self._sleep(retry_after)
                    continue
                raise SpotifyRateLimited(retry_after)

            if status >= 500:
                if retryable and failed_attempts < len(GET_RETRY_DELAYS):
                    await self._sleep(GET_RETRY_DELAYS[failed_attempts])
                    failed_attempts += 1
                    continue
                raise SpotifyUnavailable(f"{method} {path} failed", status=status)

            if status == 404 or (status == 400 and retryable and not path.startswith("search")):
                # A malformed id is a 400 "invalid id"; to a caller it is the same as unknown.
                raise SpotifyNotFound(f"{method} {path}: {_message(response)}", status=status)

            if status >= 400:
                raise SpotifyError(f"{method} {path}: {_message(response)}", status=status)

            if not response.content:
                return {}
            body = response.json()
            return body if isinstance(body, dict) else {}


def _page[ItemT: SpotifyModel](model: type[ItemT], raw: Any) -> Page[ItemT]:
    raw = raw if isinstance(raw, dict) else {}
    items: list[ItemT] = []
    for raw_item in raw.get("items") or []:
        if raw_item is None:  # search returns null entries now and then
            continue
        try:
            items.append(model.model_validate(raw_item))
        except ValidationError:
            logger.warning("skipping a %s that does not parse", model.__name__)
    return Page[model](items=items, next=raw.get("next"), total=raw.get("total"))  # type: ignore[valid-type]


def _path_id(value: str) -> str:
    """Ids end up in the URL path; never let one change which endpoint is called."""
    return quote(value, safe="")


def _retry_after(response: httpx.Response) -> int:
    try:
        return max(1, int(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1


def _message(response: httpx.Response) -> str:
    try:
        error = response.json().get("error")
    except ValueError:
        return f"HTTP {response.status_code}"
    if isinstance(error, dict):
        return str(error.get("message") or f"HTTP {response.status_code}")
    return str(error or f"HTTP {response.status_code}")
