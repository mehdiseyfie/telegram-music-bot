"""Links that open the bot's private chat at a playlist source.

Buttons under inline-mode results are deep links (`t.me/<bot>?start=t_<id>`),
not callback buttons. An inline result can be posted into any chat, and whoever
taps a callback button there may never have started the bot -- which then
cannot write to them. A deep link always lands in a private chat with the bot,
starting it if need be, and `/start t_<id>` takes it from there.

A payload may hold at most 64 characters from [A-Za-z0-9_-]; every source
value (a genre slug, a mood, a 22-character Spotify id) fits.
"""

from __future__ import annotations

from app.core.config import settings

from .sources import SourceType

PREFIXES = {
    SourceType.TRACK: "t",
    SourceType.ARTIST: "a",
    SourceType.GENRE: "g",
    SourceType.MOOD: "m",
}
_SOURCES = {prefix: source for source, prefix in PREFIXES.items()}


def encode_payload(source: SourceType, value: str) -> str:
    return f"{PREFIXES[source]}_{value}"


def decode_payload(payload: str) -> tuple[SourceType, str] | None:
    """The source a payload names, or None for anything this bot did not write.
    Whether the value is a real genre or id is `validate_source`'s business."""
    prefix, separator, value = payload.partition("_")
    if not separator or not value or prefix not in _SOURCES:
        return None
    return _SOURCES[prefix], value


def start_link(source: SourceType, value: str) -> str:
    return f"https://t.me/{settings.BOT_USERNAME}?start={encode_payload(source, value)}"
