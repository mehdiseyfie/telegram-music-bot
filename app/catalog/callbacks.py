from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from pydantic import Field


class GenrePageCB(CallbackData, prefix="gp"):
    """A page of the genre list. Out-of-range pages are clamped, not rejected:
    the list can shrink between showing a page and tapping "next"."""

    page: int = Field(ge=0, le=99)
