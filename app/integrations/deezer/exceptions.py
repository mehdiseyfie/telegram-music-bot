from __future__ import annotations

from app.integrations.errors import IntegrationError, IntegrationNotFound, IntegrationUnavailable


class DeezerError(IntegrationError):
    pass


class DeezerUnavailable(DeezerError, IntegrationUnavailable):
    """Timeouts, 5xx, and Deezer's in-body "quota exceeded" / "service busy"."""


class DeezerNotFound(DeezerError, IntegrationNotFound):
    """Deezer answers an unknown id with HTTP 200 and error code 800."""
