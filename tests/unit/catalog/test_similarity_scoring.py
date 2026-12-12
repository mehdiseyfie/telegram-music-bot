from __future__ import annotations

import pytest

from app.catalog.similarity.scoring import (
    AUDIO_WEIGHT,
    GRAPH_WEIGHT,
    NO_AUDIO_FACTOR,
    STYLE_WEIGHT,
    PoolScaler,
    audio_similarity,
    centroid,
    combine,
    era_similarity,
    graph_score,
    graph_support,
    node_graph,
    release_era,
    style_similarity,
    tempo_distance,
)
from app.integrations.reccobeats import AudioFeatures
from tests.fakes.reccobeats import sound


@pytest.mark.parametrize(
    "a, b, expected",
    [(120, 120, 0.0), (70, 140, 0.0), (140, 70, 0.0), (120, 140, 0.5), (100, 150, 1.0)],
)
def test_tempo_counts_half_and_double_time_as_the_same_feel(
    a: float, b: float, expected: float
) -> None:
    assert tempo_distance(a, b) == pytest.approx(expected)


def test_identical_sounds_are_fully_similar() -> None:
    assert audio_similarity(sound(), sound()) == pytest.approx(1.0)


def test_a_quiet_ballad_is_not_like_a_banger() -> None:
    ballad = sound(0.2, 0.2, acousticness=0.9, danceability=0.3, tempo=95)
    banger = sound(0.95, 0.9, acousticness=0.05, danceability=0.9, tempo=128)
    similarity = audio_similarity(ballad, banger)
    assert similarity is not None
    assert similarity < 0.4


def test_too_few_shared_features_are_not_compared() -> None:
    assert audio_similarity(AudioFeatures(energy=0.5), AudioFeatures(energy=0.5)) is None


def test_style_is_the_jaccard_of_genres_and_unknown_without_any() -> None:
    assert style_similarity({"Rock", "Alternative"}, {"rock"}) == pytest.approx(0.5)
    assert style_similarity({"Rock"}, {"Pop"}) == 0.0
    assert style_similarity(set(), {"Pop"}) is None


def test_the_graph_score_falls_with_rank() -> None:
    assert graph_score(0, 20) == 1.0
    assert graph_score(19, 20) == pytest.approx(0.5)
    assert graph_score(0, 1) == 1.0


def test_scores_are_weighted_over_the_axes_with_data() -> None:
    full = combine(graph=1.0, style=0.5, audio=0.8)
    expected = (GRAPH_WEIGHT * 1.0 + STYLE_WEIGHT * 0.5 + AUDIO_WEIGHT * 0.8) / (
        GRAPH_WEIGHT + STYLE_WEIGHT + AUDIO_WEIGHT
    )
    assert full == pytest.approx(expected)
    # No style data: graph and audio share the weight.
    assert combine(graph=1.0, style=None, audio=0.8) == pytest.approx(
        (GRAPH_WEIGHT + AUDIO_WEIGHT * 0.8) / (GRAPH_WEIGHT + AUDIO_WEIGHT)
    )


def test_a_candidate_without_audio_ranks_lower() -> None:
    assert combine(graph=1.0, style=1.0, audio=None) == pytest.approx(NO_AUDIO_FACTOR)


@pytest.mark.parametrize(
    "style, audio",
    [(0.0, None), (1.0, 0.5)],
    ids=["another genre, no audio", "another sound"],
)
def test_a_clear_mismatch_is_dropped(style: float, audio: float | None) -> None:
    assert combine(graph=1.0, style=style, audio=audio) is None


def test_no_shared_genre_is_only_a_penalty_when_the_sound_matches() -> None:
    kept = combine(graph=1.0, style=0.0, audio=0.9)
    assert kept is not None
    assert kept < combine(graph=1.0, style=1.0, audio=0.9)  # type: ignore[operator]


def test_the_centroid_takes_the_median_tempo() -> None:
    middle = centroid([sound(0.2, tempo=70), sound(0.4, tempo=140), sound(0.6, tempo=72)])
    assert middle is not None
    assert middle.energy == pytest.approx(0.4)
    assert middle.tempo == 72
    assert centroid([]) is None


def test_graph_support_rewards_a_two_way_relation_and_shared_neighbours() -> None:
    assert graph_support(reciprocal=False, mutual=0) == 0.0
    assert graph_support(reciprocal=True, mutual=0) == 0.5
    assert graph_support(reciprocal=True, mutual=2) == pytest.approx(0.75)
    assert graph_support(reciprocal=True, mutual=10) == 1.0
    # Rank and support together: a well-supported 10th beats an unsupported 1st.
    assert node_graph(graph_score(9, 20), 1.0) > node_graph(graph_score(0, 20), 0.0)


def test_an_era_is_a_low_quantile_of_release_years() -> None:
    # Compilations only make years later, so the era leans early.
    assert release_era([2006, 2009, 2012, 2015, 2024]) == 2009
    assert release_era([]) is None


def test_eras_far_apart_are_different() -> None:
    assert era_similarity(2009, 2009) == 1.0
    assert era_similarity(1990, 2009) == 0.0  # 19 years: entirely different
    assert era_similarity(2000, 2006) == pytest.approx(0.6)
    assert era_similarity(None, 2009) is None


def test_the_era_weighs_in_when_known() -> None:
    same = combine(graph=1.0, style=None, audio=0.8, era=1.0)
    apart = combine(graph=1.0, style=None, audio=0.8, era=0.3)
    assert same is not None and apart is not None
    assert same > combine(graph=1.0, style=None, audio=0.8) > apart  # type: ignore[operator]
    # Another generation altogether is left out.
    assert combine(graph=1.0, style=None, audio=0.9, era=0.0) is None


def test_the_graph_alone_is_not_enough() -> None:
    assert combine(graph=1.0, style=None, audio=None) is None
    assert combine(graph=1.0, style=0.5, audio=None) is not None


def test_the_pool_scaler_blends_percentiles_into_the_values() -> None:
    # ReccoBeats reads speechiness low for a whole style: 0.24 is the pool's top.
    pool = [sound(speechiness=0.03 + 0.01 * i) for i in range(20)] + [sound(speechiness=0.24)]
    scaler = PoolScaler(pool)

    top = scaler.scale(sound(speechiness=0.24)).speechiness
    low = scaler.scale(sound(speechiness=0.05)).speechiness
    assert top is not None and low is not None
    assert top - low > 0.24 - 0.05  # further apart than in absolute terms
    assert scaler.scale(sound(tempo=97)).tempo == 97  # tempo stays in BPM


def test_a_small_pool_is_not_rescaled() -> None:
    scaler = PoolScaler([sound(), sound(0.9)])
    assert scaler.scale(sound(0.3)) == sound(0.3)
