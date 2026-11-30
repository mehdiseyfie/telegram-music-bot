from app.exceptions import AppError


class PlaylistInFlightError(AppError):
    """The user asked for a playlist while their previous one is still being built."""

    key = "playlists.in_flight"


class InvalidPlaylistSizeError(AppError):
    key = "errors.unknown_choice"
