from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.integrations.spotify.auth import SCOPES
from cli import spotify_auth
from cli.spotify_auth import (
    AuthorisationFailed,
    authorize_url,
    code_from_redirect,
    exchange_code,
)

REDIRECT = "http://127.0.0.1:8888/callback"


def test_the_consent_url_asks_for_the_bots_scopes() -> None:
    url = urlparse(authorize_url(client_id="cid", redirect_uri=REDIRECT, state="s1"))
    params = {key: values[0] for key, values in parse_qs(url.query).items()}

    assert url.netloc == "accounts.spotify.com"
    assert params == {
        "client_id": "cid",
        "response_type": "code",
        "redirect_uri": REDIRECT,
        "scope": SCOPES,
        "state": "s1",
        "show_dialog": "true",
    }


def test_the_code_is_read_from_the_pasted_redirect() -> None:
    assert code_from_redirect(f"  {REDIRECT}?code=abc&state=s1 ", state="s1") == "abc"


@pytest.mark.parametrize(
    "pasted, reason",
    [
        (f"{REDIRECT}?code=abc&state=other", "state mismatch"),
        (f"{REDIRECT}?error=access_denied&state=s1", "access_denied"),
        (f"{REDIRECT}?state=s1", "no `code`"),
    ],
)
def test_a_bad_redirect_is_refused(pasted: str, reason: str) -> None:
    with pytest.raises(AuthorisationFailed, match=reason):
        code_from_redirect(pasted, state="s1")


async def test_the_code_is_exchanged_for_a_refresh_token() -> None:
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            200, json={"access_token": "a", "expires_in": 3600, "refresh_token": "r"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        token = await exchange_code(
            http=http, client_id="cid", client_secret="s", code="abc", redirect_uri=REDIRECT
        )

    assert token.refresh_token == "r"
    assert parse_qs(sent[0].content.decode()) == {
        "grant_type": ["authorization_code"],
        "code": ["abc"],
        "redirect_uri": [REDIRECT],
    }


async def test_an_answer_without_a_refresh_token_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "a", "expires_in": 3600})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(AuthorisationFailed, match="no refresh token"):
            await exchange_code(
                http=http, client_id="cid", client_secret="s", code="abc", redirect_uri=REDIRECT
            )


def _spotify_answering(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    real_client = httpx.AsyncClient

    def client(**kwargs: object) -> httpx.AsyncClient:
        kwargs.pop("proxy", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(spotify_auth.httpx, "AsyncClient", client)


async def test_an_unreachable_spotify_is_a_plain_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    _spotify_answering(monkeypatch, handler)

    with pytest.raises(AuthorisationFailed, match=r"could not reach Spotify \(ConnectTimeout\)"):
        await spotify_auth._exchange_and_identify("abc")


async def test_the_token_survives_a_failed_account_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.spotify.com":
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(
            200, json={"access_token": "a", "expires_in": 3600, "refresh_token": "r"}
        )

    _spotify_answering(monkeypatch, handler)

    token, me = await spotify_auth._exchange_and_identify("abc")

    assert (token.refresh_token, me) == ("r", {})
