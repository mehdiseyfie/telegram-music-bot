from app.core.cache import CacheBackend
from app.core.config import settings

from .client import BATCH_SIZE, HttpxReccoBeatsClient, ReccoBeatsClient
from .exceptions import ReccoBeatsError, ReccoBeatsNotFound, ReccoBeatsUnavailable
from .schemas import AudioFeatures


def create_reccobeats_client(cache: CacheBackend | None) -> ReccoBeatsClient:
    """The process-wide client. Call once, at startup."""
    return HttpxReccoBeatsClient(cache=cache, proxy=settings.MUSIC_DATA_PROXY_URL or None)


__all__ = [
    "BATCH_SIZE",
    "AudioFeatures",
    "HttpxReccoBeatsClient",
    "ReccoBeatsClient",
    "ReccoBeatsError",
    "ReccoBeatsNotFound",
    "ReccoBeatsUnavailable",
    "create_reccobeats_client",
]
