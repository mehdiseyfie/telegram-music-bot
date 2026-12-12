"""An in-memory `ReccoBeatsClient`: features by Spotify track id."""

from __future__ import annotations

from collections.abc import Sequence

from app.integrations.reccobeats import AudioFeatures


def sound(
    energy: float = 0.5,
    valence: float = 0.5,
    *,
    acousticness: float = 0.5,
    danceability: float = 0.5,
    speechiness: float = 0.1,
    tempo: float = 120.0,
) -> AudioFeatures:
    return AudioFeatures(
        energy=energy,
        valence=valence,
        acousticness=acousticness,
        danceability=danceability,
        speechiness=speechiness,
        tempo=tempo,
    )


class FakeReccoBeats:
    def __init__(self) -> None:
        self.features: dict[str, AudioFeatures] = {}
        self.requested: list[list[str]] = []
        self.failure: Exception | None = None
        self.closed = False

    async def audio_features(self, spotify_ids: Sequence[str]) -> dict[str, AudioFeatures]:
        self.requested.append(list(spotify_ids))
        if self.failure is not None:
            raise self.failure
        return {i: self.features[i] for i in spotify_ids if i in self.features}

    async def close(self) -> None:
        self.closed = True
