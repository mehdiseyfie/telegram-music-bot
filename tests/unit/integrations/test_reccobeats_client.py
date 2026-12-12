"""HttpxReccoBeatsClient against a scripted ReccoBeats (httpx.MockTransport): no network."""

from __future__ import annotations

import httpx
import pytest

from app.integrations.reccobeats import BATCH_SIZE, HttpxReccoBeatsClient, ReccoBeatsUnavailable
from tests.fakes import MockCacheBackend


def spotify_id(n: int) -> str:
    return f"{n:022d}"


def features_for(ids: list[str]) -> dict[str, object]:
    return {
        "content": [
            {
                "id": f"recco-{i}",
                "href": f"https://open.spotify.com/track/{i}",
                "energy": 0.7,
                "valence": 0.2,
                "tempo": 124.0,
                "danceability": 0.5,
            }
            for i in ids
        ]
    }


async def test_features_are_fetched_in_batches_mapped_by_href_and_cached() -> None:
    known = [spotify_id(n) for n in range(BATCH_SIZE + 5)]
    unknown = spotify_id(999)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        asked = request.url.params["ids"].split(",")
        return httpx.Response(200, json=features_for([i for i in asked if i != unknown]))

    cache = MockCacheBackend()
    recco = HttpxReccoBeatsClient(cache=cache, transport=httpx.MockTransport(handler))

    found = await recco.audio_features([*known, unknown, known[0]])
    again = await recco.audio_features([*known, unknown])

    assert set(found) == set(known) == set(again)
    assert found[known[0]].tempo == 124.0
    assert [len(r.url.params["ids"].split(",")) for r in seen] == [BATCH_SIZE, 6]
    assert cache.store[f"reccobeats:features:{unknown}"] == "null"  # the miss is remembered


async def test_an_outage_is_unavailable() -> None:
    async def no_sleep(_: float) -> None:
        return None

    recco = HttpxReccoBeatsClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(502)), sleep=no_sleep
    )

    with pytest.raises(ReccoBeatsUnavailable):
        await recco.audio_features([spotify_id(1)])
