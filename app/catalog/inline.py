"""What an inline query asks for.

`@bot shape of you` searches songs; `@bot artist: adele` artists;
`@bot genre: rock` the bot's genres. A missing prefix means songs, and the
legacy bot's prefixes (`son:`, `trk:`, `art:`) still work: people type what
they are used to (docs/REVIEW.md #16 -- its own instructions said `trk:` while it
only understood `son:`).
"""

from __future__ import annotations

from enum import StrEnum


class InlineKind(StrEnum):
    SONG = "song"
    ARTIST = "artist"
    GENRE = "genre"


# What the menu's search buttons put in the input field. Kept next to the
# parser so a button and the parser cannot disagree again.
SWITCH_TEXT = {
    InlineKind.SONG: "",
    InlineKind.ARTIST: "artist: ",
    InlineKind.GENRE: "genre: ",
}

_PREFIXES = {
    "song:": InlineKind.SONG,
    "son:": InlineKind.SONG,
    "trk:": InlineKind.SONG,
    "artist:": InlineKind.ARTIST,
    "art:": InlineKind.ARTIST,
    "genre:": InlineKind.GENRE,
}


def parse_inline_query(text: str) -> tuple[InlineKind, str]:
    """The kind of search and the search term, whitespace tidied."""
    stripped = text.strip()
    lowered = stripped.casefold()
    for prefix, kind in _PREFIXES.items():
        if lowered.startswith(prefix):
            return kind, " ".join(stripped[len(prefix) :].split())
    return InlineKind.SONG, " ".join(stripped.split())
