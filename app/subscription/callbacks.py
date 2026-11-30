from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class CheckMembershipCB(CallbackData, prefix="sub"):
    """The "I've joined" button: check again, skipping the cached answer."""
