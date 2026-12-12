"""Ranking a pool: pure, so these build pools by hand."""

from __future__ import annotations

from app.catalog.similarity.pool import ArtistNode, CandidatePool
from app.catalog.similarity.ranking import rank, score_pool
from app.integrations.reccobeats import AudioFeatures
from app.integrations.spotify import Track
from app.integrations.spotify.schemas import Album
from tests.fakes.reccobeats import sound
from tests.fakes.spotify import make_track

RAP = sound(0.75, 0.4, acousticness=0.28, danceability=0.71, speechiness=0.24)
BALLAD = sound(0.1, 0.1, acousticness=0.95, danceability=0.2, speechiness=0.03, tempo=75)


def tracks(artist_id: str, n: int, *, year: int | None = None) -> list[Track]:
    made = [make_track(f"{artist_id}{i}", artist_id=artist_id, artist=artist_id) for i in range(n)]
    if year is None:
        return made
    album = Album(name="a", release_date=f"{year}-01-01")
    return [t.model_copy(update={"album": album}) for t in made]


def pool_of(
    seed: list[Track], nodes: list[ArtistNode], features: dict[str, AudioFeatures]
) -> CandidatePool:
    return CandidatePool(
        seed_artist_id="me",
        seed_artist_name="me",
        seed_tracks=seed,
        nodes=nodes,
        features=features,
    )


def test_an_artist_whose_typical_sound_is_far_is_left_out_whole() -> None:
    seed = tracks("me", 4)
    singer = tracks("singer", 4)
    rapper = tracks("rapper", 4)
    features = {t.id: RAP for t in seed + rapper}
    features |= {t.id: BALLAD for t in singer[1:]}
    features[singer[0].id] = RAP  # one lively track does not let the singer in
    pool = pool_of(
        seed,
        [
            ArtistNode(deezer_id=1, name="singer", graph=1.0, tracks=singer),
            ArtistNode(deezer_id=2, name="rapper", graph=0.6, tracks=rapper),
        ],
        features,
    )

    by_artist = {s.track.id: s for s in score_pool(pool)}
    assert by_artist[singer[0].id].track_audio == 1.0
    assert by_artist[singer[0].id].score is None  # dropped with its artist
    chosen = {t.artists[0].id for t in rank(pool, 50)}
    assert chosen == {"me", "rapper"}


def test_an_artist_from_another_generation_is_left_out() -> None:
    seed = tracks("me", 4, year=2009)
    older = tracks("older", 3, year=2000)
    old = tracks("old", 3, year=1990)  # 19 years apart, however alike it sounds
    new = tracks("new", 3, year=2012)
    features = {t.id: RAP for t in seed + older + old + new}
    pool = pool_of(
        seed,
        [
            ArtistNode(deezer_id=1, name="older", graph=0.9, tracks=older),
            ArtistNode(deezer_id=2, name="old", graph=0.9, tracks=old),
            ArtistNode(deezer_id=3, name="new", graph=0.9, tracks=new),
        ],
        features,
    )

    scores = {s.artist: s.score for s in score_pool(pool)}
    assert scores["new"] > scores["older"]  # type: ignore[operator]
    assert scores["old"] is None


def test_the_graph_alone_does_not_keep_a_candidate() -> None:
    seed = tracks("me", 4)
    unheard = tracks("unheard", 2)  # no features, no genres
    tagged = tracks("tagged", 2)  # no features, a genre in common
    pool = pool_of(
        seed,
        [
            ArtistNode(deezer_id=1, name="unheard", graph=1.0, tracks=unheard),
            ArtistNode(deezer_id=2, name="tagged", graph=0.8, genres=["Rap"], tracks=tagged),
        ],
        {},
    )
    pool.seed_genres = ["Rap"]

    scores = {s.artist: s for s in score_pool(pool)}
    assert (scores["unheard"].track_audio, scores["unheard"].artist_audio) == (None, None)
    assert scores["unheard"].score is None
    assert scores["tagged"].score is not None  # its genre vouches for it


def test_the_seed_artists_own_tracks_need_no_data_to_vouch_for_them() -> None:
    seed = tracks("me", 3)
    pool = pool_of(seed, [], {})

    assert [t.id for t in rank(pool, 50)] == [t.id for t in seed]
