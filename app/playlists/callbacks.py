"""Callback data for building playlists.

`value` is a genre slug, a mood, or a Spotify id. The pattern keeps it to what
those can contain -- in particular no `:`, aiogram's separator -- so a
hand-crafted button is rejected before any handler runs (docs/REVIEW.md #27).
"""

from __future__ import annotations

from typing import Annotated

from aiogram.filters.callback_data import CallbackData
from pydantic import AfterValidator, Field

from app.catalog.sources import SourceType

from .models import PLAYLIST_SIZES


def _offered_size(count: int) -> int:
    if count not in PLAYLIST_SIZES:
        raise ValueError(f"playlist size {count} is not offered")
    return count


SourceValue = Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,40}$")]
PlaylistSize = Annotated[int, AfterValidator(_offered_size)]


class ChooseSizeCB(CallbackData, prefix="ps"):
    """Ask how many tracks a playlist from this source should have."""

    source: SourceType
    value: SourceValue


class BuildCB(CallbackData, prefix="pb"):
    """Build a playlist of `count` tracks from this source."""

    source: SourceType
    value: SourceValue
    count: PlaylistSize
