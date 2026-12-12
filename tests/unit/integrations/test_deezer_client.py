"""HttpxDeezerClient against a scripted Deezer (httpx.MockTransport): no network."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from app.integrations.deezer import DeezerError, DeezerUnavailable, HttpxDeezerClient
from app.integrations.deezer.client import BLOCKED_PAUSE_SECONDS
from app.integrations.http import RequestPacer
from tests.fakes import MockCacheBackend

TRACK = {
    "id": 1109731,
    "title": "Lose Yourself",
    "isrc": "USIR10211559",
    "bpm": 171.6,
    "artist": {"id": 13, "name": "Eminem"},
    "album": {"id": 103248, "title": "8 Mile"},
    "contributors": [{"id": 13, "name": "Eminem"}],
}


def client(
    handler: Callable[[httpx.Request], httpx.Response], cache: MockCacheBackend | None = None
) -> tuple[HttpxDeezerClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    async def no_sleep(_: float) -> None:
        return None

    deezer = HttpxDeezerClient(cache=cache, transport=httpx.MockTransport(record), sleep=no_sleep)
    return deezer, seen


async def test_a_track_is_found_by_isrc_and_cached() -> None:
    cache = MockCacheBackend()
    deezer, seen = client(lambda r: httpx.Response(200, json=TRACK), cache)

    first = await deezer.track_by_isrc("usir10211559")
    second = await deezer.track_by_isrc("USIR10211559")

    assert first == second
    assert first is not None
    assert (first.artist.name, first.bpm, first.artist_ids) == ("Eminem", 171.6, {13})
    assert [r.url.path for r in seen] == ["/track/isrc:USIR10211559"]  # once


async def test_an_unknown_isrc_is_none_and_remembered() -> None:
    cache = MockCacheBackend()
    error = {"error": {"type": "DataException", "message": "no data", "code": 800}}
    deezer, seen = client(lambda r: httpx.Response(200, json=error), cache)

    assert await deezer.track_by_isrc("FIUM70700632") is None
    assert await deezer.track_by_isrc("FIUM70700632") is None
    assert len(seen) == 1
    assert cache.ttls["deezer:isrc:FIUM70700632"] < 7 * 24 * 3600  # a miss is kept briefly


async def test_a_malformed_isrc_is_not_sent() -> None:
    deezer, seen = client(lambda r: httpx.Response(200, json=TRACK))

    assert await deezer.track_by_isrc("../artist/13") is None
    assert seen == []


async def test_related_artists_and_top_tracks_skip_malformed_items() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/related"):
            return httpx.Response(200, json={"data": [{"id": 2, "name": "D12"}, {"name": "no id"}]})
        return httpx.Response(200, json={"data": [{k: v for k, v in TRACK.items() if k != "isrc"}]})

    deezer, seen = client(handler)

    assert [a.name for a in await deezer.related_artists(13)] == ["D12"]
    [top] = await deezer.artist_top_tracks(13)
    assert (top.title, top.isrc) == ("Lose Yourself", None)
    assert seen[0].url.params["limit"] == "20"


async def test_album_genres() -> None:
    album = {"id": 1, "genres": {"data": [{"id": 116, "name": "Rap/Hip Hop"}]}}
    deezer, _ = client(lambda r: httpx.Response(200, json=album))

    assert await deezer.album_genres(1) == ["Rap/Hip Hop"]


async def test_a_busy_deezer_is_retried_once() -> None:
    answers = iter([
        httpx.Response(200, json={"error": {"type": "Exception", "code": 4}}),
        httpx.Response(200, json={"data": [{"id": 2, "name": "D12"}]}),
    ])
    deezer, seen = client(lambda r: next(answers))

    assert [a.id for a in await deezer.related_artists(13)] == [2]
    assert len(seen) == 2


@pytest.mark.parametrize(
    "response, error",
    [
        (httpx.Response(503), DeezerUnavailable),
        (httpx.Response(200, json={"error": {"code": 700}}), DeezerUnavailable),
        (httpx.Response(200, json={"error": {"code": 300}}), DeezerError),
        (httpx.Response(200, text="<html>"), DeezerError),
    ],
)
async def test_failures_become_deezer_errors(
    response: httpx.Response, error: type[Exception]
) -> None:
    deezer, _ = client(lambda r: response)

    with pytest.raises(error):
        await deezer.related_artists(13)


async def test_network_errors_are_retried_then_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow VPN", request=request)

    deezer, seen = client(handler)

    with pytest.raises(DeezerUnavailable):
        await deezer.artist_top_tracks(13)
    assert len(seen) == 3


async def test_a_403_block_pauses_deezer_instead_of_extending_it() -> None:
    now = [1000.0]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(403, text="Access Denied")

    async def no_sleep(_: float) -> None:
        return None

    deezer = HttpxDeezerClient(
        transport=httpx.MockTransport(handler), sleep=no_sleep, clock=lambda: now[0]
    )

    with pytest.raises(DeezerUnavailable):
        await deezer.related_artists(13)
    with pytest.raises(DeezerUnavailable):
        await deezer.related_artists(14)
    assert len(seen) == 1  # the second call was never sent

    now[0] += BLOCKED_PAUSE_SECONDS + 1
    with pytest.raises(DeezerUnavailable):
        await deezer.related_artists(15)
    assert len(seen) == 2


async def test_requests_are_paced_under_deezers_limit() -> None:
    now = [0.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    pacer = RequestPacer(rate=2, per=5.0, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        await pacer.wait()
        now[0] += 1.0

    assert slept == [3.0]  # the third request waits until the first is 5 s old
