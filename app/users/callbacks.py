from __future__ import annotations

from aiogram.filters.callback_data import CallbackData

from app.i18n import Language


class LanguageCB(CallbackData, prefix="lang"):
    language: Language
