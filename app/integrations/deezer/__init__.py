from app.core.cache import CacheBackend
from app.core.config import settings

from .client import RELATED_LIMIT, TOP_LIMIT, DeezerClient, HttpxDeezerClient
from .exceptions import DeezerError, DeezerNotFound, DeezerUnavailable
from .schemas import DeezerAlbum, DeezerArtist, DeezerTrack


def create_deezer_client(cache: CacheBackend | None) -> DeezerClient:
    """The process-wide client. Call once, at startup."""
    return HttpxDeezerClient(cache=cache, proxy=settings.MUSIC_DATA_PROXY_URL or None)


__all__ = [
    "RELATED_LIMIT",
    "TOP_LIMIT",
    "DeezerAlbum",
    "DeezerArtist",
    "DeezerClient",
    "DeezerError",
    "DeezerNotFound",
    "DeezerTrack",
    "DeezerUnavailable",
    "HttpxDeezerClient",
    "create_deezer_client",
]
