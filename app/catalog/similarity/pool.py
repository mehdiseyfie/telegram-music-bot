"""Everything a similar-music build gathered, before any of it is judged.

Gathering talks to Spotify, Deezer and ReccoBeats; judging (`ranking.py`) does
not. Keeping the two apart lets a pool be saved and ranked again offline, to
tune the scoring without sending a single request.
"""

from __future__ import annotations

from pydantic import BaseModel

from app.integrations.reccobeats import AudioFeatures
from app.integrations.spotify import Track


class ArtistNode(BaseModel):
    """An artist in the similarity graph, and what was found about it."""

    deezer_id: int
    name: str
    # 0..1: how close the artist is in the graph (`scoring.node_graph`).
    graph: float
    # 0..1: how much the rest of the graph agrees (`scoring.graph_support`).
    support: float = 0.0
    # 1: related to the seed; 2: related to the seed's related artists.
    hop: int = 1
    genres: list[str] = []
    tracks: list[Track] = []


class CandidatePool(BaseModel):
    seed_artist_id: str
    seed_artist_name: str
    seed_track: Track | None = None
    # The seed artist's own tracks, the seed track left out.
    seed_tracks: list[Track] = []
    seed_genres: list[str] = []
    nodes: list[ArtistNode] = []
    # Spotify track id -> audio features, for the tracks ReccoBeats knows.
    features: dict[str, AudioFeatures] = {}

    def all_tracks(self) -> list[Track]:
        seed = [self.seed_track] if self.seed_track else []
        return [*seed, *self.seed_tracks, *(t for node in self.nodes for t in node.tracks)]
