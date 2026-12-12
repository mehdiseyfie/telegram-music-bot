from __future__ import annotations

import pytest

from app.catalog.similarity.selection import (
    Candidate,
    artist_cap,
    normalize_name,
    normalize_title,
    seed_artist_cap,
    select,
)
from app.integrations.spotify import Track
from tests.fakes.spotify import make_track


def by(artist: str, n: int, *, score: float = 0.9) -> list[Candidate]:
    return [
        Candidate(make_track(f"{artist}{i}", name=f"{artist} {i}", artist_id=artist), score)
        for i in range(n)
    ]


def ids(tracks: list[Track]) -> list[str]:
    return [t.id for t in tracks]


def test_caps() -> None:
    assert (seed_artist_cap(50), seed_artist_cap(100)) == (10, 20)
    assert (artist_cap(50), artist_cap(100), artist_cap(10)) == (3, 5, 2)


def test_the_seed_track_leads_and_counts_against_its_artist() -> None:
    seed = make_track("seed", artist_id="me")
    chosen = select(
        candidates=[*by("me", 20, score=1.0), *by("x", 5), *by("y", 5)],
        count=10,
        seed_artist_id="me",
        seed_track=seed,
    )
    artists = [t.artists[0].id for t in chosen]
    assert chosen[0].id == "seed"
    assert artists.count("me") == 2  # 20% of 10, the seed included
    assert artists.count("x") == artists.count("y") == 2


def test_a_shared_credit_counts_against_every_artist_on_it() -> None:
    duet = make_track("duet", artists=[("x", "X"), ("me", "Me")])
    chosen = select(
        candidates=[Candidate(duet, 1.0), *by("me", 5)],
        count=5,
        seed_artist_id="me",
    )
    assert ids(chosen) == ["duet"]  # the seed artist's one slot (20% of 5) is the duet


def test_the_same_recording_or_song_is_taken_once() -> None:
    a = make_track("a", name="Creep", isrc="GBAYE9200070")
    a_again = make_track("a2", name="Creep (Single)", isrc="GBAYE9200070", artist_id="other")
    a_remaster = make_track("a3", name="Creep - Remastered 2009")
    chosen = select(
        candidates=[Candidate(a, 0.9), Candidate(a_again, 0.8), Candidate(a_remaster, 0.7)],
        count=10,
        seed_artist_id="nobody",
    )
    assert ids(chosen) == ["a"]


def test_best_first_but_one_artist_does_not_play_twice_in_a_row() -> None:
    chosen = select(
        candidates=[*by("x", 2, score=0.9), *by("y", 1, score=0.5)],
        count=10,
        seed_artist_id="nobody",
    )
    assert ids(chosen) == ["x0", "y0", "x1"]


def test_fewer_candidates_mean_fewer_tracks() -> None:
    assert len(select(candidates=by("x", 1), count=50, seed_artist_id="nobody")) == 1


@pytest.mark.parametrize(
    "raw, normalized",
    [
        ("Creep - Remastered 2009", "creep"),
        ("Lose Yourself (From 8 Mile)", "lose yourself"),
        ("Song [Live]", "song"),
        ("(Intro)", "intro"),
        ("رقص روی جنازت", "رقص روی جنازت"),
    ],
)
def test_titles_are_compared_without_release_details(raw: str, normalized: str) -> None:
    assert normalize_title(raw) == normalized


def test_names_ignore_case_accents_punctuation_and_a_leading_the() -> None:
    assert normalize_name("The Smashing Pumpkins") == normalize_name("smashing pumpkins")
    assert normalize_name("Beyoncé") == normalize_name("BEYONCE")
