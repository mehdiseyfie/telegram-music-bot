"""Proof of life for the container healthcheck.

A polling bot serves no HTTP, so there is nothing for Docker to probe. The bot
instead touches `HEARTBEAT_FILE` every `HEARTBEAT_INTERVAL_SECONDS` from its
own event loop, and `python -m cli healthcheck` reports unhealthy when the
file is older than a few intervals -- which is what a wedged event loop looks
like from the outside. A crashed bot exits, and `restart: unless-stopped`
handles that on its own.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)


def touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(int(time.time())))


async def beat_forever(path: Path, *, interval: float) -> None:
    while True:
        try:
            touch(path)
        except OSError:
            logger.warning("could not write the heartbeat file %s", path, exc_info=True)
        await asyncio.sleep(interval)


def age_seconds(path: Path) -> float | None:
    """How long ago the last beat was, or None if there has never been one."""
    try:
        return time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return None
