"""The parts of Deezer's objects the bot reads. Deezer's public API needs no key."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DeezerModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class DeezerArtist(DeezerModel):
    id: int
    name: str


class DeezerAlbum(DeezerModel):
    id: int
    title: str | None = None


class DeezerTrack(DeezerModel):
    id: int
    title: str
    # Only on /track/{id} and /track/isrc:{isrc}, not in lists such as /artist/{id}/top.
    isrc: str | None = None
    # 0 when Deezer has not measured it, which is common.
    bpm: float | None = None
    artist: DeezerArtist
    album: DeezerAlbum | None = None
    contributors: list[DeezerArtist] = []

    @property
    def artist_ids(self) -> set[int]:
        return {self.artist.id, *(a.id for a in self.contributors)}
