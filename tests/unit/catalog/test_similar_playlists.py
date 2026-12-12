"""Artist and track playlists of similar music, end to end over the fakes:
ISRC mapping, the related-artists graph, namesakes, gates, diversity and the
fallbacks when a source has nothing."""

from __future__ import annotations

import pytest

from app.catalog.services import find_tracks
from app.catalog.similarity import SimilaritySources
from app.catalog.similarity import services as similarity_services
from app.catalog.sources import SourceType
from app.core.config import settings
from app.integrations.deezer import DeezerUnavailable
from app.integrations.reccobeats import ReccoBeatsUnavailable
from app.integrations.spotify import Page, Track
from tests.fakes import FakeDeezer, FakeReccoBeats, FakeSpotify
from tests.fakes.reccobeats import sound
from tests.fakes.spotify import make_artist, make_track

SEED_ISRC = "GBAAA0000001"
LIKE_SEED = sound(0.6, 0.4)
NEARLY = sound(0.62, 0.42, tempo=122)


def page(*tracks: Track) -> list[Page[Track]]:
    return [Page[Track](items=list(tracks))]


@pytest.fixture
def world(spotify: FakeSpotify, deezer: FakeDeezer, reccobeats: FakeReccoBeats) -> None:
    """A seed track by Seed Band (rock) and four related artists:

    - Close Band: rock too, confirmed on Spotify by shared song titles;
    - Twin: two Spotify artists share the name; only one has an ISRC Deezer
      credits to Twin;
    - Pop Star: a different genre, and no audio features to vouch for it;
    - Loud Band: rock, but nothing like the seed's sound.
    """
    seed = make_track("seed", name="Seed Song", artist="Seed Band", artist_id="sp-seed")
    seed = seed.model_copy(update={"external_ids": {"isrc": SEED_ISRC}})
    spotify.add_tracks(seed)
    spotify.add_artists(make_artist("sp-seed", name="Seed Band"))
    own = [
        make_track(f"s{i}", name=f"Own {i}", artist="Seed Band", artist_id="sp-seed")
        for i in range(6)
    ]
    spotify.track_pages['artist:"Seed Band"'] = page(seed, *own)

    deezer.add_artist(1, "Seed Band", genres=["Rock"], titles=["Seed Song"], related=[2, 3, 4, 5])
    deezer.add_artist(2, "Close Band", genres=["Rock", "Alternative"], titles=["Alpha", "Beta"])
    deezer.add_artist(3, "Twin", genres=["Rock"], titles=["Zeta"])
    deezer.add_artist(4, "Pop Star", genres=["Pop"], titles=["Hit"])
    deezer.add_artist(5, "Loud Band", genres=["Rock"], titles=["Noise", "Roar"])
    deezer.add_isrc(SEED_ISRC, 1)
    deezer.add_isrc("GBTWN0000000", 3)

    def by(artist_id: str, name: str, *titles: str, isrcs: str | None = None) -> list[Track]:
        """`isrcs`: the registrant prefix of their ISRCs, numbered from 0."""
        return [
            make_track(
                f"{artist_id}-{i}",
                name=t,
                artist=name,
                artist_id=artist_id,
                isrc=f"{isrcs}{i:07d}" if isrcs else None,
            )
            for i, t in enumerate(titles)
        ]

    close = by("sp-close", "Close Band", "Alpha", "Beta", "Gamma")
    remaster = make_track(
        "sp-close-r", name="Alpha - Remastered 2011", artist="Close Band", artist_id="sp-close"
    )
    spotify.track_pages['artist:"Close Band"'] = page(*close, remaster)
    fake_twin = by("sp-twin-fake", "Twin", "Other", isrcs="USFAK")
    twin = by("sp-twin", "Twin", "Real One", "Real Two", isrcs="GBTWN")
    spotify.track_pages['artist:"Twin"'] = page(*fake_twin, *twin)
    spotify.track_pages['artist:"Pop Star"'] = page(*by("sp-pop", "Pop Star", "Hit"))
    spotify.track_pages['artist:"Loud Band"'] = page(*by("sp-loud", "Loud Band", "Noise", "Roar"))

    reccobeats.features.update({"seed": LIKE_SEED})
    for track_id in [t.id for t in own] + ["sp-close-0", "sp-close-1", "sp-close-2", "sp-close-r"]:
        reccobeats.features[track_id] = NEARLY
    for track_id in ["sp-twin-0", "sp-twin-1", "sp-twin-fake-0"]:
        reccobeats.features[track_id] = sound(0.55, 0.45, tempo=60)  # half-time feel
    for track_id in ["sp-loud-0", "sp-loud-1"]:
        reccobeats.features[track_id] = sound(
            1.0, 1.0, acousticness=0.0, danceability=1.0, tempo=175
        )


async def similar_to(
    spotify: FakeSpotify, similarity: SimilaritySources, source: SourceType, value: str, count: int
) -> list[Track]:
    selection = await find_tracks(
        spotify=spotify,
        similarity=similarity,
        source_type=source,
        source_value=value,
        count=count,
    )
    return selection.tracks


def artists_of(tracks: list[Track]) -> list[str]:
    return [t.artists[0].id for t in tracks]


@pytest.mark.usefixtures("world")
async def test_a_track_playlist_holds_similar_artists(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)

    assert tracks[0].id == "seed"
    by_artist = artists_of(tracks)
    # 10 tracks: the seed artist gets 2 (20%), every other artist 2 at most.
    assert by_artist.count("sp-seed") == 2
    assert by_artist.count("sp-close") == 2
    assert by_artist.count("sp-twin") == 2
    # Fewer than asked for, honestly: nothing unrelated fills the gap.
    assert len(tracks) == 6


@pytest.mark.usefixtures("world")
async def test_namesakes_other_styles_and_other_sounds_are_left_out(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 50)

    chosen = set(artists_of(tracks))
    assert "sp-twin-fake" not in chosen  # a namesake: its ISRC is nobody's on Deezer
    assert "sp-loud" not in chosen  # same genre, but nothing like the seed's sound
    assert "sp-pop" not in chosen  # another genre, and no sound to say otherwise


@pytest.mark.usefixtures("world")
async def test_the_same_song_is_not_taken_twice(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 100)

    names = [t.name for t in tracks if t.artists[0].id == "sp-close"]
    assert sorted(names) in (
        ["Alpha", "Beta", "Gamma"],
        ["Alpha - Remastered 2011", "Beta", "Gamma"],
    )


@pytest.mark.usefixtures("world")
async def test_the_closest_sound_ranks_first(
    spotify: FakeSpotify, similarity: SimilaritySources, reccobeats: FakeReccoBeats
) -> None:
    reccobeats.features["s0"] = LIKE_SEED  # identical to the seed

    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)

    assert [t.id for t in tracks[:2]] == ["seed", "s0"]


@pytest.mark.usefixtures("world")
async def test_without_deezer_only_the_seed_artists_share_is_returned(
    spotify: FakeSpotify, similarity: SimilaritySources, deezer: FakeDeezer
) -> None:
    deezer.failure = DeezerUnavailable("down")

    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 50)

    assert tracks[0].id == "seed"
    assert set(artists_of(tracks)) == {"sp-seed"}
    assert len(tracks) == 7  # under the 10-track cap: all Seed Band has


@pytest.mark.usefixtures("world")
async def test_without_audio_features_graph_and_style_still_decide(
    spotify: FakeSpotify, similarity: SimilaritySources, reccobeats: FakeReccoBeats
) -> None:
    reccobeats.failure = ReccoBeatsUnavailable("down")

    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 50)

    chosen = set(artists_of(tracks))
    assert {"sp-seed", "sp-close", "sp-twin"} <= chosen
    assert "sp-twin-fake" not in chosen


@pytest.mark.usefixtures("world")
async def test_a_seed_deezer_does_not_know_gets_no_graph(
    spotify: FakeSpotify, similarity: SimilaritySources, deezer: FakeDeezer
) -> None:
    deezer.isrcs.clear()

    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)

    assert set(artists_of(tracks)) == {"sp-seed"}
    assert not any(c[0] == "related_artists" for c in deezer.calls)


@pytest.mark.usefixtures("world")
async def test_an_artist_playlist_is_mostly_other_artists(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    tracks = await similar_to(spotify, similarity, SourceType.ARTIST, "sp-seed", 10)

    by_artist = artists_of(tracks)
    assert by_artist.count("sp-seed") == 2
    assert {"sp-close", "sp-twin"} <= set(by_artist)


@pytest.mark.usefixtures("world")
async def test_the_budget_ends_gathering_and_keeps_what_was_found(
    spotify: FakeSpotify, similarity: SimilaritySources, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "SIMILAR_BUILD_BUDGET_SECONDS", 0.3)
    monkeypatch.setattr(similarity_services, "FEATURES_RESERVE_SECONDS", 0.1)
    spotify.stalled_queries.add('artist:"Close Band"')

    tracks = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)

    chosen = set(artists_of(tracks))
    assert "sp-close" not in chosen
    assert {"sp-seed", "sp-twin"} <= chosen


@pytest.mark.usefixtures("world")
async def test_a_second_build_is_served_from_the_cache(
    spotify: FakeSpotify, similarity: SimilaritySources
) -> None:
    first = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)
    searches = len(spotify.searched_queries())

    second = await similar_to(spotify, similarity, SourceType.TRACK, "seed", 10)

    assert [t.id for t in second] == [t.id for t in first]
    assert len(spotify.searched_queries()) == searches  # no Spotify search the second time


async def test_the_graph_rewards_agreement_and_adds_shared_neighbours(
    spotify: FakeSpotify, similarity: SimilaritySources, deezer: FakeDeezer
) -> None:
    seed = make_track("seed", artist="Seed Band", artist_id="sp-seed", isrc=SEED_ISRC)
    deezer.add_artist(1, "Seed Band", related=[2, 3, 4])
    deezer.add_artist(2, "First", related=[9])  # does not list the seed back
    deezer.add_artist(3, "Second", related=[1, 2, 9])  # lists the seed and a neighbour
    deezer.add_artist(4, "Third", related=[])
    deezer.add_artist(9, "Shared")
    deezer.add_isrc(SEED_ISRC, 1)

    pool = await similarity_services.gather_pool(
        spotify=spotify,
        sources=similarity,
        seed_artist_id="sp-seed",
        seed_artist_name="Seed Band",
        seed_track=seed,
        count=50,
    )

    nodes = {n.name: n for n in pool.nodes}
    assert [n.name for n in pool.nodes][:2] == ["Second", "First"]  # agreement beats rank
    assert nodes["Second"].support > nodes["First"].support == 0.0
    assert (nodes["Shared"].hop, nodes["Shared"].support) == (2, 0.5)  # listed by two of four
    # Shared by two neighbours, it outranks the last related artist nobody else lists.
    assert nodes["Shared"].graph > nodes["Third"].graph
    assert nodes["Shared"].graph < nodes["First"].graph
