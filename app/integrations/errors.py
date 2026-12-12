"""What can go wrong talking to a keyless music-data API (Deezer, ReccoBeats).

Each provider subclasses these, so a caller can handle one provider
(`DeezerUnavailable`) or every source of optional data at once
(`IntegrationError`): the similarity builder treats them all as "no data here".
"""

from __future__ import annotations


class IntegrationError(Exception):
    """Base class. `status` is the HTTP status when there was a response."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class IntegrationUnavailable(IntegrationError):
    """A timeout, network failure, 5xx or rate limit that retrying did not cure."""


class IntegrationNotFound(IntegrationError):
    """The provider does not know the thing asked for."""
