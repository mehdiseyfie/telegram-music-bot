"""How alike a candidate is to the seed, on four axes:

- graph: how close its artist is to the seed's in Deezer's related-artists
  graph -- its rank there, and whether the relation holds both ways and is
  shared by the seed's other neighbours;
- style: overlap of the artists' Deezer genres (Jaccard);
- audio: vibe and rhythm -- energy, valence, acousticness, danceability,
  speechiness (which tells rap from singing) and tempo (BPM, half and double
  time counting as the same feel), for the track and for its artist as a whole;
- era: how far apart the two artists' release years are.

    score = sum(w_i * s_i) / sum(w_i), over the axes that have data

A candidate with no audio data is ranked lower (`NO_AUDIO_FACTOR`). One is
dropped (`None`), never used as filler, when its audio clearly does not match,
when it is from another generation, or when nothing about its music vouches
for it: no audio and no genre in common (or no genre on record at all) --
being near the seed in the graph alone is not enough.
"""

from __future__ import annotations

import bisect
import statistics
from collections.abc import Collection, Sequence

from app.integrations.reccobeats import AudioFeatures

GRAPH_WEIGHT = 0.30
STYLE_WEIGHT = 0.20
AUDIO_WEIGHT = 0.40
ERA_WEIGHT = 0.10

# Weights of the 0..1 features in the audio distance; tempo is weighed separately.
FEATURE_WEIGHTS: dict[str, float] = {
    "energy": 0.25,
    "valence": 0.20,
    "acousticness": 0.15,
    "danceability": 0.15,
    "speechiness": 0.10,
}
TEMPO_WEIGHT = 0.15
# A tempo this many BPM away counts as entirely different.
TEMPO_SCALE = 40.0
# Below this much of the total weight, two feature sets are not compared.
MIN_AUDIO_COVERAGE = 0.3

# Gates: under these a candidate is left out, however close its artist is.
MIN_AUDIO_SIMILARITY = 0.55
MIN_STYLE_SIMILARITY = 0.0  # no genre in common at all
MIN_ERA_SIMILARITY = 0.0  # releases ERA_SCALE or more years apart
NO_AUDIO_FACTOR = 0.85

# The related artists' rank score falls from 1.0 (first) to this (last).
GRAPH_FLOOR = 0.5
# An artist's graph score: this much from its rank, the rest from `graph_support`.
GRAPH_RANK_SHARE = 0.6
# This many of the seed's neighbours listing an artist count as full support.
MUTUAL_SATURATION = 4

# Release years this far apart count as different generations. Spotify dates
# a release, not the recording, so an old artist can look newer (re-issues,
# compilations) but a new one never looks older: a gap this wide is real.
ERA_SCALE = 15.0
# An artist's era: this quantile of its release years. Low, because Spotify
# dates the release, not the recording -- compilations only ever make it later.
ERA_QUANTILE = 0.25

# Relative audio comparison: features become percentiles of the candidate pool,
# blended with their absolute values. ReccoBeats reads some styles low across
# the board (speechiness of Persian rap: 0.05-0.25); ranks within the pool
# still tell them apart.
RELATIVE_SHARE = 0.5
MIN_SCALE_POOL = 20


def graph_score(rank: int, size: int) -> float:
    """`rank` 0 is Deezer's closest related artist."""
    if size <= 1:
        return 1.0
    return 1.0 - (1.0 - GRAPH_FLOOR) * min(rank, size - 1) / (size - 1)


def graph_support(*, reciprocal: bool, mutual: int) -> float:
    """0..1: half for the seed being in the artist's own related list, half for
    how many of the seed's other neighbours also list the artist."""
    return 0.5 * reciprocal + 0.5 * min(1.0, mutual / MUTUAL_SATURATION)


def node_graph(rank_score: float, support: float) -> float:
    return GRAPH_RANK_SHARE * rank_score + (1.0 - GRAPH_RANK_SHARE) * support


def style_similarity(a: Collection[str], b: Collection[str]) -> float | None:
    """Jaccard of two genre sets; None when either artist has no genre on record."""
    if not a or not b:
        return None
    set_a, set_b = {g.casefold() for g in a}, {g.casefold() for g in b}
    return len(set_a & set_b) / len(set_a | set_b)


def release_era(years: Sequence[int]) -> float | None:
    """When an artist's releases begin, roughly: a low quantile of the years."""
    if not years:
        return None
    ordered = sorted(years)
    return float(ordered[round(ERA_QUANTILE * (len(ordered) - 1))])


def era_similarity(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return 1.0 - min(1.0, abs(a - b) / ERA_SCALE)


def tempo_distance(a: float, b: float) -> float:
    """0 (same feel) .. 1. 70 and 140 BPM are the same groove, counted half-time."""
    gap = min(abs(a - b), abs(2 * a - b), abs(a - 2 * b))
    return min(1.0, gap / TEMPO_SCALE)


def audio_similarity(seed: AudioFeatures, other: AudioFeatures) -> float | None:
    """1 - the weighted mean distance over the features both have; None if too few."""
    total = 0.0
    distance = 0.0
    for name, weight in FEATURE_WEIGHTS.items():
        a, b = getattr(seed, name), getattr(other, name)
        if a is None or b is None:
            continue
        total += weight
        distance += weight * min(1.0, abs(a - b))
    if seed.tempo and other.tempo:
        total += TEMPO_WEIGHT
        distance += TEMPO_WEIGHT * tempo_distance(seed.tempo, other.tempo)
    if total < MIN_AUDIO_COVERAGE:
        return None
    return 1.0 - distance / total


def centroid(features: Sequence[AudioFeatures]) -> AudioFeatures | None:
    """The typical sound of a set of tracks: the mean of each feature, the
    median tempo (a mean of 70 and 140 BPM would describe neither)."""
    if not features:
        return None
    values: dict[str, float | None] = {}
    for name in FEATURE_WEIGHTS:
        present = [v for f in features if (v := getattr(f, name)) is not None]
        values[name] = statistics.fmean(present) if present else None
    tempos = [f.tempo for f in features if f.tempo]
    values["tempo"] = statistics.median(tempos) if tempos else None
    return AudioFeatures.model_validate(values)


class PoolScaler:
    """Rescales features against the pool they are compared within.

    Each 0..1 feature becomes `RELATIVE_SHARE` of its percentile among the
    pool's values plus the rest of its absolute value. Tempo stays in BPM.
    A pool too small to rank in is left as it is.
    """

    def __init__(self, pool: Sequence[AudioFeatures]) -> None:
        self.active = len(pool) >= MIN_SCALE_POOL
        self._values = {
            name: sorted(v for f in pool if (v := getattr(f, name)) is not None)
            for name in FEATURE_WEIGHTS
        }

    def scale(self, features: AudioFeatures) -> AudioFeatures:
        if not self.active:
            return features
        values: dict[str, float | None] = {"tempo": features.tempo}
        for name in FEATURE_WEIGHTS:
            value = getattr(features, name)
            values[name] = None if value is None else self._blend(name, value)
        return AudioFeatures.model_validate(values)

    def _blend(self, name: str, value: float) -> float:
        ordered = self._values[name]
        if not ordered:
            return value
        below = bisect.bisect_left(ordered, value)
        equal = bisect.bisect_right(ordered, value) - below
        percentile = (below + equal / 2) / len(ordered)
        return RELATIVE_SHARE * percentile + (1.0 - RELATIVE_SHARE) * value


def combine(
    *, graph: float, style: float | None, audio: float | None, era: float | None = None
) -> float | None:
    """The candidate's score, or None when it fails a gate.

    Deezer's genres are coarse and sparse ("Alternative" vs "Folk" for artists
    that sound alike), so no shared genre is a penalty, not a verdict: the
    candidate is dropped only if there is no audio to vouch for it either.
    The graph alone never keeps a candidate: Deezer relates artists by shared
    listeners, which for small scenes (Persian rap) means mostly pop singers.
    """
    if audio is None and (style is None or style <= MIN_STYLE_SIMILARITY):
        return None
    if audio is not None and audio < MIN_AUDIO_SIMILARITY:
        return None
    if era is not None and era <= MIN_ERA_SIMILARITY:
        return None
    parts = [(GRAPH_WEIGHT, graph)]
    if style is not None:
        parts.append((STYLE_WEIGHT, style))
    if audio is not None:
        parts.append((AUDIO_WEIGHT, audio))
    if era is not None:
        parts.append((ERA_WEIGHT, era))
    score = sum(w * s for w, s in parts) / sum(w for w, _ in parts)
    return score if audio is not None else score * NO_AUDIO_FACTOR
