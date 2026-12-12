"""Audio features as ReccoBeats reports them: Spotify's old /audio-features
fields, keyed back to the Spotify track through `href`."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

SPOTIFY_TRACK_URL = re.compile(r"open\.spotify\.com/track/([0-9A-Za-z]{22})")


class AudioFeatures(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    # All in 0..1 except tempo (BPM).
    energy: float | None = None
    valence: float | None = None
    acousticness: float | None = None
    danceability: float | None = None
    speechiness: float | None = None
    instrumentalness: float | None = None
    tempo: float | None = None


class AudioFeaturesItem(AudioFeatures):
    href: str | None = None

    @property
    def spotify_id(self) -> str | None:
        match = SPOTIFY_TRACK_URL.search(self.href or "")
        return match.group(1) if match else None

    def features(self) -> AudioFeatures:
        return AudioFeatures.model_validate(self.model_dump(exclude={"href"}))
