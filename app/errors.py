"""The one place an exception turns into a message for the user.

`AppError` is a broken rule the user can act on: it is rendered in their
language and logged at INFO. Anything else is a bug: it is logged with its
traceback and the user gets a generic apology, never the exception text
(which can carry SQL, URLs or tokens).

Registered with `dispatcher.errors.register(on_error)`. aiogram's
`ErrorsMiddleware` wraps every outer middleware too, so a failure while
registering the user lands here as well.
"""

from __future__ import annotations

import logging
from typing import Any

from aiogram.types import ErrorEvent, User

from app.exceptions import AppError
from app.i18n import Language, language_from_telegram, t
from app.users.cache import UserContext

logger = logging.getLogger(__name__)


def _language(data: dict[str, Any]) -> Language:
    user: UserContext | None = data.get("user")
    if user is not None:
        return user.language
    from_user: User | None = data.get("event_from_user")
    return language_from_telegram(from_user.language_code if from_user else None)


async def on_error(event: ErrorEvent, **data: Any) -> bool:
    exception = event.exception
    if isinstance(exception, AppError):
        logger.info("rule broken: %s %s", exception.key, exception.params)
        text = t(exception.key, _language(data), **exception.params)
    else:
        logger.error("unhandled error while handling an update", exc_info=exception)
        text = t("errors.generic", _language(data))

    update = event.update
    try:
        if update.callback_query is not None:
            # An alert also stops the button's loading spinner.
            await update.callback_query.answer(text, show_alert=True)
        elif update.message is not None:
            await update.message.answer(text)
        elif update.inline_query is not None:
            # No place for a message: an empty answer at least ends the spinner.
            await update.inline_query.answer([], cache_time=5, is_personal=True)
    except Exception:
        # Telegram itself may be what failed; the original error is logged above.
        logger.warning("could not tell the user about the error", exc_info=True)
    return True
