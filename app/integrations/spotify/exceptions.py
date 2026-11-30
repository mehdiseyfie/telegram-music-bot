"""What can go wrong talking to Spotify, as types a caller can act on.

These are infrastructure errors, not `AppError`s: the integration does not know
what a user should be told. The job or handler that called Spotify decides
(Phase 4 maps `SpotifyRateLimited` to "try again in a minute", for instance);
anything it leaves unhandled reaches `on_error` as a generic failure.
"""

from __future__ import annotations


class SpotifyError(Exception):
    """Base class. `status` is the HTTP status when there was a response."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class SpotifyAuthError(SpotifyError):
    """The bot's own credentials or refresh token were rejected.

    Not something a retry fixes: someone has to run `python -m cli spotify-auth`
    and update `SPOTIFY_REFRESH_TOKEN`.
    """


class SpotifyRateLimited(SpotifyError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limited by Spotify, retry after {retry_after}s", status=429)
        self.retry_after = retry_after


class SpotifyUnavailable(SpotifyError):
    """A 5xx or a network failure that retrying did not cure (or could not
    safely retry: a POST that may already have taken effect)."""


class SpotifyNotFound(SpotifyError):
    """The track, artist or playlist does not exist (or the id is malformed)."""
