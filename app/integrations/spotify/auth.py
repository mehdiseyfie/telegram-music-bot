"""The bot's own Spotify login: a stored refresh token, exchanged for short-lived
access tokens as needed.

The bot creates every playlist on one Spotify account of its own (docs/REVIEW.md #1),
so there is exactly one token for the whole process. Concurrent requests that
find it expired share a single refresh -- the lock -- instead of each hitting
the accounts service.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

import httpx
from pydantic import ValidationError

from .exceptions import SpotifyAuthError, SpotifyUnavailable
from .schemas import TokenResponse

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
# What the bot's account must grant: write its own playlists, and read its own
# profile (`cli spotify-auth` shows which account and plan was authorised).
SCOPES = "playlist-modify-public playlist-modify-private user-read-private"
# Refresh this long before the token actually expires, so a request that starts
# just before the deadline does not arrive just after it.
EXPIRY_MARGIN_SECONDS = 60

REAUTHORISE_HINT = "run `python -m cli spotify-auth` and put the new value in SPOTIFY_REFRESH_TOKEN"


class RefreshTokenAuth:
    def __init__(
        self,
        *,
        http: httpx.AsyncClient,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._credentials = httpx.BasicAuth(client_id, client_secret)
        self._refresh_token = refresh_token
        self._clock = clock
        self._access_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def access_token(self) -> str:
        if self._is_fresh():
            assert self._access_token is not None
            return self._access_token
        async with self._lock:
            # Another request may have refreshed while this one waited.
            if not self._is_fresh():
                await self._refresh()
            assert self._access_token is not None
            return self._access_token

    def invalidate(self, token: str) -> None:
        """Forget `token` after Spotify rejected it, unless it was already replaced."""
        if self._access_token == token:
            self._access_token = None
            self._expires_at = 0.0

    def _is_fresh(self) -> bool:
        return self._access_token is not None and self._clock() < self._expires_at

    async def _refresh(self) -> None:
        try:
            response = await self._http.post(
                TOKEN_URL,
                data={"grant_type": "refresh_token", "refresh_token": self._refresh_token},
                auth=self._credentials,
            )
        except httpx.TransportError as exc:
            raise SpotifyUnavailable(f"token refresh failed: {exc!r}") from exc

        if response.status_code in (400, 401):
            # `invalid_grant` (revoked or wrong token) or `invalid_client`.
            error = _error_code(response)
            raise SpotifyAuthError(
                f"Spotify rejected the bot's credentials ({error}); {REAUTHORISE_HINT}",
                status=response.status_code,
            )
        if response.status_code >= 500:
            raise SpotifyUnavailable("token refresh failed", status=response.status_code)
        response.raise_for_status()

        try:
            token = TokenResponse.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise SpotifyUnavailable("unreadable token response") from exc

        self._access_token = token.access_token
        self._expires_at = self._clock() + token.expires_in - EXPIRY_MARGIN_SECONDS
        if token.refresh_token and token.refresh_token != self._refresh_token:
            # Keep using the new one in this process. The old one usually stays
            # valid, but if restarts start failing, update SPOTIFY_REFRESH_TOKEN.
            logger.warning("Spotify rotated the refresh token; using the new one until restart")
            self._refresh_token = token.refresh_token


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json().get("error", "unknown"))
    except ValueError:
        return "unknown"
