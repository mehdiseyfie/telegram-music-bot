"""Navigation: /start and the main menu.

Phase 1 placeholder. Phase 2 replaces the reply with the localized main menu
and registers the user through the `user` middleware.
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router(name="menu")

PLACEHOLDER_GREETING = "🎵 The bot is being rebuilt. The menu is coming back soon."


@router.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(PLACEHOLDER_GREETING)
