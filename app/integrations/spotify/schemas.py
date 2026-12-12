"""The parts of Spotify's objects the bot reads.

`extra="ignore"` and generous defaults on purpose: Spotify adds fields freely,
and Development Mode leaves some out (an artist's `followers` and `images`
among them, which crashed the legacy inline search -- docs/REVIEW.md #16). A field
the bot does not strictly need is optional here.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class SpotifyModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Image(SpotifyModel):
    url: str
    height: int | None = None
    width: int | None = None


class Followers(SpotifyModel):
    total: int | None = None


class ArtistRef(SpotifyModel):
    """An artist as it appears inside a track."""

    id: str
    name: str


class Album(SpotifyModel):
    name: str | None = None
    images: list[Image] = []
    # "2002-10-28", "2002-10" or "2002". The date of *this* release: a 1970s
    # song on a 2006 compilation says 2006.
    release_date: str | None = None

    @property
    def year(self) -> int | None:
        head = (self.release_date or "")[:4]
        return int(head) if head.isdigit() and int(head) > 0 else None


class Track(SpotifyModel):
    id: str
    name: str
    uri: str
    artists: list[ArtistRef] = []
    album: Album | None = None
    duration_ms: int | None = None
    # {"isrc": "GBAYE9200070"}: the same recording on every service and release.
    external_ids: dict[str, str] = {}

    @property
    def isrc(self) -> str | None:
        isrc = self.external_ids.get("isrc")
        return isrc.upper() if isrc else None

    @property
    def year(self) -> int | None:
        return self.album.year if self.album else None

    @property
    def artist_ids(self) -> set[str]:
        return {a.id for a in self.artists}

    @property
    def artist_name(self) -> str | None:
        return self.artists[0].name if self.artists else None

    @property
    def image_url(self) -> str | None:
        return self.album.images[0].url if self.album and self.album.images else None


class Artist(SpotifyModel):
    id: str
    name: str
    uri: str
    genres: list[str] = []
    images: list[Image] = []
    followers: Followers | None = None

    @property
    def image_url(self) -> str | None:
        return self.images[0].url if self.images else None


class Page[ItemT: SpotifyModel](SpotifyModel):
    """One page of a paged result. `items` holds only the items that parsed:
    search sometimes returns `null` entries, and one malformed item should cost
    that item, not the whole page."""

    items: list[ItemT]
    next: str | None = None
    total: int | None = None


class SpotifyPlaylist(SpotifyModel):
    id: str
    external_urls: dict[str, str] = {}

    @property
    def url(self) -> str:
        return self.external_urls.get("spotify") or f"https://open.spotify.com/playlist/{self.id}"


class TokenResponse(SpotifyModel):
    access_token: str
    expires_in: int
    # Spotify may rotate the refresh token on a refresh; usually it does not.
    refresh_token: str | None = None
    scope: str | None = None
