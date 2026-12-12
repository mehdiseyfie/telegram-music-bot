"""From scored candidates to the playlist: best first, within the diversity
caps, without the same recording twice."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.integrations.spotify import Track

# The seed artist's share of the playlist.
SEED_ARTIST_SHARE = 0.2
# Every other artist: at most count / ARTIST_SHARE_DIVISOR tracks (5 of 100).
ARTIST_SHARE_DIVISOR = 20
MIN_PER_ARTIST = 2

# " - Remastered 2011", " - Radio Edit", "(feat. X)", "[Live]"
_TITLE_SUFFIX = re.compile(r"\s+-\s+.*$")
_TITLE_BRACKETS = re.compile(r"[(\[][^)\]]*[)\]]")


@dataclass(frozen=True, slots=True)
class Candidate:
    track: Track
    score: float


def seed_artist_cap(count: int) -> int:
    return max(1, math.floor(count * SEED_ARTIST_SHARE))


def artist_cap(count: int) -> int:
    return max(MIN_PER_ARTIST, math.ceil(count / ARTIST_SHARE_DIVISOR))


def normalize_name(name: str) -> str:
    """For comparing names across services: case, accents, punctuation and a
    leading "The" do not count. Letters of any script are kept."""
    text = unicodedata.normalize("NFKD", name).casefold()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    words = "".join(ch if ch.isalnum() else " " for ch in text).split()
    if len(words) > 1 and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def normalize_title(title: str) -> str:
    """The song, not the release: "Creep - Remastered 2011" is "creep"."""
    stripped = _TITLE_BRACKETS.sub(" ", _TITLE_SUFFIX.sub("", title))
    return normalize_name(stripped) or normalize_name(title)


def select(
    *,
    candidates: Iterable[Candidate],
    count: int,
    seed_artist_id: str,
    seed_track: Track | None = None,
) -> list[Track]:
    """Up to `count` tracks: the seed track first, then the best candidates.

    A track counts against the cap of every artist it credits; any track
    crediting the seed artist counts against the seed artist's smaller cap.
    """
    chosen: list[Track] = []
    used: Counter[str] = Counter()
    seen_ids: set[str] = set()
    seen_isrcs: set[str] = set()
    seen_songs: set[tuple[str, str]] = set()

    def fits(track: Track) -> bool:
        if track.id in seen_ids or (track.isrc and track.isrc in seen_isrcs):
            return False
        if _song_key(track) in seen_songs:
            return False
        for artist_id in track.artist_ids:
            cap = seed_artist_cap(count) if artist_id == seed_artist_id else artist_cap(count)
            if used[artist_id] >= cap:
                return False
        return True

    def take(track: Track) -> None:
        chosen.append(track)
        seen_ids.add(track.id)
        if track.isrc:
            seen_isrcs.add(track.isrc)
        seen_songs.add(_song_key(track))
        used.update(track.artist_ids)

    if seed_track is not None:
        take(seed_track)
    for candidate in sorted(candidates, key=lambda c: c.score, reverse=True):
        if len(chosen) >= count:
            break
        if fits(candidate.track):
            take(candidate.track)

    if seed_track is None:
        return _spread(chosen)
    return [chosen[0], *_spread(chosen[1:])]


def _primary_artist(track: Track) -> str:
    return track.artists[0].id if track.artists else ""


def _song_key(track: Track) -> tuple[str, str]:
    return _primary_artist(track), normalize_title(track.name)


def _spread(tracks: Sequence[Track]) -> list[Track]:
    """Keep the ranking, but avoid two tracks by the same artist in a row where
    a later track by someone else can go in between."""
    remaining = list(tracks)
    ordered: list[Track] = []
    while remaining:
        previous = _primary_artist(ordered[-1]) if ordered else None
        index = next(
            (i for i, t in enumerate(remaining) if _primary_artist(t) != previous),
            0,
        )
        ordered.append(remaining.pop(index))
    return ordered
