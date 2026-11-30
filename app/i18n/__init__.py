"""User-visible text, in every language the bot speaks.

Every string a user can see goes through `t()`. Messages are `str.format`
templates in `en.py` and `fa.py`; a unit test keeps the two files in step
(same keys, same placeholders), so a missing translation is a failing test,
not a "Missing text for key" message in production.

The bot's parse mode is HTML. Templates may contain markup; values passed in
as params are inserted verbatim, so a view must `html.escape` anything it did
not write itself (a track name, a username) before passing it here.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from . import en, fa


class Language(StrEnum):
    EN = "en"
    FA = "fa"


DEFAULT_LANGUAGE = Language.EN

MESSAGES: dict[Language, dict[str, str]] = {
    Language.EN: en.MESSAGES,
    Language.FA: fa.MESSAGES,
}


def language_from_telegram(language_code: str | None) -> Language:
    """A new user's language from Telegram's `language_code` ("fa", "fa-IR", ...)."""
    if language_code and language_code.lower().startswith(Language.FA):
        return Language.FA
    return DEFAULT_LANGUAGE


def t(key: str, language: Language, **params: Any) -> str:
    """The message for `key` in `language`, falling back to the default language.

    A key missing from the default language is a bug and raises `KeyError`.
    """
    template = MESSAGES[language].get(key) or MESSAGES[DEFAULT_LANGUAGE][key]
    return template.format(**params)
