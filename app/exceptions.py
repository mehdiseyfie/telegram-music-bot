"""The exception a service raises when a rule is broken.

Unlike the FastAPI template's `AppException`, this knows nothing about the
transport: it carries an i18n key and the values its message needs, and the
dispatcher's error handler (Phase 2) renders it in the user's language. That is
what keeps services callable from a handler, a background job, a CLI command
or a test alike.

    raise PlaylistInFlightError()            # key fixed by the subclass
    raise AppError("errors.generic", retry_in=30)
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    key: str = "errors.generic"

    def __init__(self, key: str | None = None, **params: Any) -> None:
        if key is not None:
            self.key = key
        self.params = params
        super().__init__(self.key)
