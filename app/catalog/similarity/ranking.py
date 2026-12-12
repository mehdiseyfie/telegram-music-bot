"""Judging a gathered pool: scores for every candidate, then the playlist.

Pure: no network, so a saved pool can be ranked again with other settings.

Audio is compared in two ways and the two are blended:
- the track against the seed's sound;
- the artist's typical sound (the centroid of its tracks) against the seed's.
An artist whose typical sound is far from the seed's is left out as a whole:
one lively track by a ballad singer should not let the singer in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.integrations.reccobeats import AudioFeatures
from app.integrations.spotify import Track

from .pool import CandidatePool
from .scoring import (
    PoolScaler,
    audio_similarity,
    centroid,
    combine,
    era_similarity,
    release_era,
    style_similarity,
)
from .selection import Candidate, select

# The artist's typical sound's share of a track's audio score.
ARTIST_AUDIO_SHARE = 0.5
# An artist needs this many tracks with features to have a typical sound.
MIN_PROFILE_TRACKS = 3
# Below this, an artist's typical sound is too far from the seed's.
MIN_ARTIST_AUDIO = 0.65


@dataclass(frozen=True, slots=True)
class Scored:
    """A candidate and the parts of its score, for logs and for tuning."""

    track: Track
    artist: str
    graph: float
    style: float | None
    track_audio: float | None
    artist_audio: float | None
    era: float | None
    # None: left out (a gate, or its artist's sound).
    score: float | None


def score_pool(pool: CandidatePool) -> list[Scored]:
    features = pool.features
    scaler = PoolScaler([features[t.id] for t in pool.all_tracks() if t.id in features])

    def sound(track: Track) -> AudioFeatures | None:
        raw = features.get(track.id)
        return scaler.scale(raw) if raw else None

    seed_sound = sound(pool.seed_track) if pool.seed_track else None
    if seed_sound is None:
        seed_sound = centroid([s for t in pool.seed_tracks if (s := sound(t))])
    seed_own = [*([pool.seed_track] if pool.seed_track else []), *pool.seed_tracks]
    seed_era = release_era(_years(seed_own))

    scored: list[Scored] = []
    scored += _score_group(
        pool.seed_tracks,
        artist=pool.seed_artist_name,
        graph=1.0,
        # The seed artist's style is its own, genres on record or not: its
        # tracks need no other data to vouch for them.
        style=1.0,
        era=1.0 if seed_era is not None else None,
        seed_sound=seed_sound,
        sound=sound,
        gate_artist=False,
    )
    for node in pool.nodes:
        scored += _score_group(
            node.tracks,
            artist=node.name,
            graph=node.graph,
            style=style_similarity(pool.seed_genres, node.genres),
            era=era_similarity(seed_era, release_era(_years(node.tracks))),
            seed_sound=seed_sound,
            sound=sound,
            gate_artist=True,
        )
    return scored


def rank(pool: CandidatePool, count: int) -> list[Track]:
    candidates = [Candidate(s.track, s.score) for s in score_pool(pool) if s.score is not None]
    return select(
        candidates=candidates,
        count=count,
        seed_artist_id=pool.seed_artist_id,
        seed_track=pool.seed_track,
    )


def _score_group(
    tracks: Sequence[Track],
    *,
    artist: str,
    graph: float,
    style: float | None,
    era: float | None,
    seed_sound: AudioFeatures | None,
    sound: Callable[[Track], AudioFeatures | None],
    gate_artist: bool,
) -> list[Scored]:
    sounds = {t.id: s for t in tracks if (s := sound(t)) is not None}
    profile = centroid(list(sounds.values())) if len(sounds) >= MIN_PROFILE_TRACKS else None
    artist_audio = audio_similarity(seed_sound, profile) if seed_sound and profile else None
    artist_out = gate_artist and artist_audio is not None and artist_audio < MIN_ARTIST_AUDIO

    result = []
    for track in tracks:
        own = sounds.get(track.id)
        track_audio = audio_similarity(seed_sound, own) if seed_sound and own else None
        audio = _blend(track_audio, artist_audio)
        score = None if artist_out else combine(graph=graph, style=style, audio=audio, era=era)
        result.append(
            Scored(
                track=track,
                artist=artist,
                graph=graph,
                style=style,
                track_audio=track_audio,
                artist_audio=artist_audio,
                era=era,
                score=score,
            )
        )
    return result


def _blend(track_audio: float | None, artist_audio: float | None) -> float | None:
    if track_audio is None:
        return artist_audio
    if artist_audio is None:
        return track_audio
    return ARTIST_AUDIO_SHARE * artist_audio + (1.0 - ARTIST_AUDIO_SHARE) * track_audio


def _years(tracks: Sequence[Track]) -> list[int]:
    return [year for t in tracks if (year := t.year) is not None]
