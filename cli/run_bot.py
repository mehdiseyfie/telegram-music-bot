import asyncio
import contextlib

from app.bot import run_polling


def run_bot() -> None:
    """Start the bot (long polling). Stop it with Ctrl+C."""
    # aiogram stops polling cleanly on SIGINT; the KeyboardInterrupt that still
    # reaches asyncio.run is not an error.
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_polling())
