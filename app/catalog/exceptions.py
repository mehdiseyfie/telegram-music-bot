from app.exceptions import AppError


class UnknownChoiceError(AppError):
    """A genre, mood, artist or track the bot does not offer or Spotify does not know.

    Reaching this means the callback data was stale or hand-crafted; the user is
    asked to pick again rather than shown an error page.
    """

    key = "errors.unknown_choice"
