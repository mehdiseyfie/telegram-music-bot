"""HttpxSpotifyClient against a scripted Spotify (httpx.MockTransport): no network."""

from __future__ import annotations

import asyncio
import base64
import json
from collections import defaultdict, deque
from urllib.parse import parse_qs

import httpx
import pytest

from app.integrations.spotify import (
    HttpxSpotifyClient,
    SpotifyAuthError,
    SpotifyError,
    SpotifyNotFound,
    SpotifyRateLimited,
    SpotifyUnavailable,
)
from app.integrations.spotify.auth import RefreshTokenAuth
from app.integrations.spotify.schemas import Album

TRACK = {
    "id": "t1",
    "name": "Song",
    "uri": "spotify:track:t1",
    "artists": [{"id": "a", "name": "A"}],
}


class FakeSpotifyServer:
    """Answers token requests itself and API requests from per-path scripts.

    A script is a queue of responses; the last one repeats once the queue is down to it.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.token_requests: list[httpx.Request] = []
        self.token_script: deque[httpx.Response] = deque()
        self.scripts: dict[tuple[str, str], deque[httpx.Response | Exception]] = defaultdict(deque)
        self._issued = 0

    def script(self, method: str, path: str, *responses: httpx.Response | Exception) -> None:
        self.scripts[(method, f"/v1/{path}")].extend(responses)

    def api_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host == "api.spotify.com"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "accounts.spotify.com":
            self.token_requests.append(request)
            if self.token_script:
                return self.token_script.popleft()
            self._issued += 1
            return httpx.Response(
                200, json={"access_token": f"tok{self._issued}", "expires_in": 3600}
            )

        # The raw (still percent-encoded) path: that is what decides the endpoint.
        path = request.url.raw_path.decode().partition("?")[0]
        queue = self.scripts[(request.method, path)]
        if not queue:
            raise AssertionError(f"unscripted request {request.method} {path}")
        item = queue.popleft() if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def server() -> FakeSpotifyServer:
    return FakeSpotifyServer()


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def client(server: FakeSpotifyServer, sleeps: list[float]) -> HttpxSpotifyClient:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    return HttpxSpotifyClient(
        client_id="cid",
        client_secret="secret",
        refresh_token="refresh-1",
        transport=httpx.MockTransport(server.handler),
        sleep=fake_sleep,
    )


def ok(body: object) -> httpx.Response:
    return httpx.Response(200, json=body)


# --- authentication ----------------------------------------------------------


async def test_first_call_refreshes_with_the_stored_token(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", ok(TRACK))

    await client.get_track("t1")

    [token_request] = server.token_requests
    assert parse_qs(token_request.content.decode()) == {
        "grant_type": ["refresh_token"],
        "refresh_token": ["refresh-1"],
    }
    expected = "Basic " + base64.b64encode(b"cid:secret").decode()
    assert token_request.headers["Authorization"] == expected
    assert server.api_requests()[0].headers["Authorization"] == "Bearer tok1"


async def test_the_access_token_is_reused_until_it_expires(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", ok(TRACK))

    for _ in range(3):
        await client.get_track("t1")

    assert len(server.token_requests) == 1


async def test_concurrent_requests_share_one_refresh(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", ok(TRACK))

    await asyncio.gather(*(client.get_track("t1") for _ in range(5)))

    assert len(server.token_requests) == 1


async def test_an_expired_token_is_refreshed() -> None:
    now = [0.0]
    issued = iter(["first", "second"])

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": next(issued), "expires_in": 3600})

    auth = RefreshTokenAuth(
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        client_id="cid",
        client_secret="secret",
        refresh_token="r",
        clock=lambda: now[0],
    )

    assert await auth.access_token() == "first"
    now[0] = 3600 - 61  # still inside the margin
    assert await auth.access_token() == "first"
    now[0] = 3600 - 59  # within a minute of expiry: refreshed early
    assert await auth.access_token() == "second"


async def test_a_rejected_access_token_is_refreshed_once_and_retried(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(401), ok(TRACK))

    track = await client.get_track("t1")

    assert track.id == "t1"
    assert len(server.token_requests) == 2
    assert server.api_requests()[-1].headers["Authorization"] == "Bearer tok2"


async def test_a_second_rejection_is_an_auth_error(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(401))

    with pytest.raises(SpotifyAuthError):
        await client.get_track("t1")
    assert len(server.api_requests()) == 2


async def test_a_revoked_refresh_token_says_how_to_fix_it(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.token_script.append(httpx.Response(400, json={"error": "invalid_grant"}))

    with pytest.raises(SpotifyAuthError, match=r"invalid_grant.*cli spotify-auth"):
        await client.get_track("t1")


async def test_a_rotated_refresh_token_is_used_from_then_on(server: FakeSpotifyServer) -> None:
    now = [0.0]
    auth = RefreshTokenAuth(
        http=httpx.AsyncClient(transport=httpx.MockTransport(server.handler)),
        client_id="cid",
        client_secret="secret",
        refresh_token="refresh-1",
        clock=lambda: now[0],
    )
    server.token_script.append(
        httpx.Response(
            200, json={"access_token": "a", "expires_in": 3600, "refresh_token": "refresh-2"}
        )
    )

    await auth.access_token()
    now[0] = 10_000
    await auth.access_token()

    sent = [parse_qs(r.content.decode())["refresh_token"][0] for r in server.token_requests]
    assert sent == ["refresh-1", "refresh-2"]


# --- rate limits, server errors, network errors -----------------------------


async def test_a_short_rate_limit_is_waited_out_once(
    client: HttpxSpotifyClient, server: FakeSpotifyServer, sleeps: list[float]
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(429, headers={"Retry-After": "2"}), ok(TRACK))

    assert (await client.get_track("t1")).id == "t1"
    assert sleeps == [2]


async def test_a_long_rate_limit_is_handed_to_the_caller(
    client: HttpxSpotifyClient, server: FakeSpotifyServer, sleeps: list[float]
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(429, headers={"Retry-After": "30"}))

    with pytest.raises(SpotifyRateLimited) as caught:
        await client.get_track("t1")
    assert caught.value.retry_after == 30
    assert sleeps == []


async def test_server_errors_on_a_read_are_retried_with_backoff(
    client: HttpxSpotifyClient, server: FakeSpotifyServer, sleeps: list[float]
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(503), httpx.Response(502), ok(TRACK))

    assert (await client.get_track("t1")).id == "t1"
    assert sleeps == [0.5, 1.5]


async def test_server_errors_on_a_read_eventually_give_up(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", httpx.Response(503))

    with pytest.raises(SpotifyUnavailable):
        await client.get_track("t1")
    assert len(server.api_requests()) == 3


async def test_a_write_is_never_retried(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    """A 5xx after POST /me/playlists may mean the playlist exists; a retry would duplicate it."""
    server.script("POST", "me/playlists", httpx.Response(500))

    with pytest.raises(SpotifyUnavailable):
        await client.create_playlist(name="x", description="y")
    assert len(server.api_requests()) == 1


async def test_network_errors_are_retried_for_reads_only(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "tracks/t1", httpx.ConnectTimeout("slow"), ok(TRACK))
    server.script("POST", "me/playlists", httpx.ReadTimeout("slow"))

    assert (await client.get_track("t1")).id == "t1"
    with pytest.raises(SpotifyUnavailable):
        await client.create_playlist(name="x", description="y")


@pytest.mark.parametrize("status", [404, 400])
async def test_unknown_or_malformed_ids_are_not_found(
    client: HttpxSpotifyClient, server: FakeSpotifyServer, status: int
) -> None:
    server.script(
        "GET", "artists/nope", httpx.Response(status, json={"error": {"message": "invalid id"}})
    )

    with pytest.raises(SpotifyNotFound, match="invalid id"):
        await client.get_artist("nope")


async def test_a_bad_search_is_a_plain_error(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script("GET", "search", httpx.Response(400, json={"error": {"message": "bad query"}}))

    with pytest.raises(SpotifyError) as caught:
        await client.search_tracks("x")
    assert not isinstance(caught.value, SpotifyNotFound)
    assert caught.value.status == 400


# --- endpoints ---------------------------------------------------------------


async def test_search_sends_the_query_and_drops_unusable_items(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script(
        "GET",
        "search",
        ok({"tracks": {"items": [TRACK, None, {"name": "no id"}], "next": None, "total": 3}}),
    )

    page = await client.search_tracks('genre:"rock"', limit=10, offset=20)

    assert [track.id for track in page.items] == ["t1"]
    assert (page.next, page.total) == (None, 3)
    assert dict(server.api_requests()[0].url.params) == {
        "q": 'genre:"rock"',
        "type": "track",
        "limit": "10",
        "offset": "20",
    }


async def test_an_artist_without_followers_or_images_still_parses(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    """docs/REVIEW.md #16: the legacy inline `art:` search crashed on these."""
    server.script(
        "GET",
        "search",
        ok({"artists": {"items": [{"id": "a", "name": "A", "uri": "spotify:artist:a"}]}}),
    )

    [artist] = (await client.search_artists("A")).items

    assert (artist.followers, artist.image_url, artist.genres) == (None, None, [])


async def test_ids_cannot_change_the_endpoint(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.scripts[("GET", "/v1/tracks/..%2Fme")].append(ok(TRACK))

    await client.get_track("../me")

    assert server.api_requests()[0].url.raw_path == b"/v1/tracks/..%2Fme"


async def test_create_playlist_posts_to_me_playlists(
    client: HttpxSpotifyClient, server: FakeSpotifyServer
) -> None:
    server.script(
        "POST", "me/playlists", httpx.Response(201, json={"id": "p1", "external_urls": {}})
    )

    playlist = await client.create_playlist(name="Mix", description="by the bot")

    assert playlist.url == "https://open.spotify.com/playlist/p1"
    assert json.loads(server.api_requests()[0].content) == {
        "name": "Mix",
        "description": "by the bot",
        "public": True,
    }


@pytest.mark.parametrize("count, chunks", [(1, [1]), (100, [100]), (250, [100, 100, 50])])
async def test_items_are_added_in_chunks_of_100(
    client: HttpxSpotifyClient, server: FakeSpotifyServer, count: int, chunks: list[int]
) -> None:
    server.script("POST", "playlists/p1/items", httpx.Response(201, json={"snapshot_id": "s"}))
    uris = [f"spotify:track:{i}" for i in range(count)]

    await client.add_playlist_items("p1", uris)

    bodies = [json.loads(r.content)["uris"] for r in server.api_requests()]
    assert [len(body) for body in bodies] == chunks
    assert [uri for body in bodies for uri in body] == uris


async def test_after_a_long_retry_after_nothing_is_sent_until_it_passes(
    server: FakeSpotifyServer,
) -> None:
    now = [0.0]

    async def no_sleep(_: float) -> None:
        return None

    spotify = HttpxSpotifyClient(
        client_id="id",
        client_secret="secret",
        refresh_token="refresh",
        transport=httpx.MockTransport(server.handler),
        sleep=no_sleep,
        clock=lambda: now[0],
    )
    server.script(
        "GET", "tracks/t1", httpx.Response(429, headers={"Retry-After": "600"}), ok(TRACK)
    )

    with pytest.raises(SpotifyRateLimited):
        await spotify.get_track("t1")
    sent = len(server.api_requests())

    now[0] = 599.5
    with pytest.raises(SpotifyRateLimited) as caught:
        await spotify.get_track("t1")
    assert caught.value.retry_after == 1
    assert len(server.api_requests()) == sent  # nothing went out

    now[0] = 601.0
    assert (await spotify.get_track("t1")).id == "t1"


@pytest.mark.parametrize(
    "release_date, year",
    [("2002-10-28", 2002), ("2002-10", 2002), ("1999", 1999), ("0000", None), (None, None)],
)
def test_a_release_date_gives_its_year(release_date: str | None, year: int | None) -> None:
    assert Album(release_date=release_date).year == year
