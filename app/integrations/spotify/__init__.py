from app.core.config import settings

from .client import (
    PLAYLIST_ADD_LIMIT,
    SEARCH_PAGE_LIMIT,
    HttpxSpotifyClient,
    SpotifyClient,
)
from .exceptions import (
    SpotifyAuthError,
    SpotifyError,
    SpotifyNotFound,
    SpotifyRateLimited,
    SpotifyUnavailable,
)
from .schemas import Artist, ArtistRef, Page, SpotifyPlaylist, Track


def create_spotify_client() -> SpotifyClient:
    """The process-wide client, configured from settings. Call once, at startup."""
    settings.require("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_REFRESH_TOKEN")
    return HttpxSpotifyClient(
        client_id=settings.SPOTIFY_CLIENT_ID,
        client_secret=settings.SPOTIFY_CLIENT_SECRET.get_secret_value(),
        refresh_token=settings.SPOTIFY_REFRESH_TOKEN.get_secret_value(),
        proxy=settings.SPOTIFY_PROXY_URL or None,
        timeout=settings.SPOTIFY_TIMEOUT_SECONDS,
    )


__all__ = [
    "PLAYLIST_ADD_LIMIT",
    "SEARCH_PAGE_LIMIT",
    "Artist",
    "ArtistRef",
    "HttpxSpotifyClient",
    "Page",
    "SpotifyAuthError",
    "SpotifyClient",
    "SpotifyError",
    "SpotifyNotFound",
    "SpotifyPlaylist",
    "SpotifyRateLimited",
    "SpotifyUnavailable",
    "Track",
    "create_spotify_client",
]
