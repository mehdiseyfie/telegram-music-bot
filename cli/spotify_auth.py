"""Log in as the bot's Spotify account once, and print its refresh token.

Run it yourself, on any machine with a browser:

    python -m cli spotify-auth

It prints a Spotify consent URL. Log in with the account that should own the
playlists (while the app is in Development Mode that account needs Premium),
approve, and paste back the address your browser was sent to -- the page will
fail to load, which is expected: nothing listens on the redirect URI, the code
is in the URL itself. Put the printed line in `.env`.

The redirect URI must be registered in the Spotify app's settings exactly as
`SPOTIFY_REDIRECT_URI` spells it, and must be a loopback IP such as
http://127.0.0.1:8888/callback: Spotify rejects "localhost".
"""

from __future__ import annotations

import asyncio
import secrets
import sys
import webbrowser
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import typer

from app.core.config import settings
from app.integrations.spotify.auth import AUTHORIZE_URL, SCOPES, TOKEN_URL
from app.integrations.spotify.schemas import TokenResponse

ME_URL = "https://api.spotify.com/v1/me"


class AuthorisationFailed(Exception):
    pass


def authorize_url(*, client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
        # Always show the consent page, so you see which account you are logged in as.
        "show_dialog": "true",
    })
    return f"{AUTHORIZE_URL}?{query}"


def code_from_redirect(redirected_to: str, *, state: str) -> str:
    params = parse_qs(urlparse(redirected_to.strip()).query)
    if "error" in params:
        raise AuthorisationFailed(f"Spotify refused: {params['error'][0]}")
    if params.get("state", [None])[0] != state:
        # Not the answer to the request this run made.
        raise AuthorisationFailed("the pasted URL is not from this login attempt (state mismatch)")
    try:
        return params["code"][0]
    except KeyError:
        raise AuthorisationFailed("the pasted URL has no `code` parameter") from None


async def exchange_code(
    *, http: httpx.AsyncClient, client_id: str, client_secret: str, code: str, redirect_uri: str
) -> TokenResponse:
    response = await http.post(
        TOKEN_URL,
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri},
        auth=httpx.BasicAuth(client_id, client_secret),
    )
    if response.status_code != 200:
        raise AuthorisationFailed(
            f"code exchange failed: HTTP {response.status_code} {response.text}"
        )
    token = TokenResponse.model_validate(response.json())
    if not token.refresh_token:
        raise AuthorisationFailed("Spotify returned no refresh token")
    return token


async def _exchange_and_identify(code: str) -> tuple[TokenResponse, dict]:
    async with httpx.AsyncClient(timeout=30, proxy=settings.SPOTIFY_PROXY_URL or None) as http:
        try:
            token = await exchange_code(
                http=http,
                client_id=settings.SPOTIFY_CLIENT_ID,
                client_secret=settings.SPOTIFY_CLIENT_SECRET.get_secret_value(),
                code=code,
                redirect_uri=settings.SPOTIFY_REDIRECT_URI,
            )
        except httpx.TransportError as exc:
            raise AuthorisationFailed(
                f"could not reach Spotify ({type(exc).__name__}). Check the connection, or set "
                "SPOTIFY_PROXY_URL, and run the command again: a code works only once."
            ) from exc
        # Only names the account; the token is what matters, so never lose it over this.
        try:
            me = await http.get(ME_URL, headers={"Authorization": f"Bearer {token.access_token}"})
        except httpx.TransportError:
            return token, {}
        return token, (me.json() if me.status_code == 200 else {})


def spotify_auth() -> None:
    """Log in as the bot's Spotify account and print SPOTIFY_REFRESH_TOKEN."""
    settings.require("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "SPOTIFY_REDIRECT_URI")
    if urlparse(settings.SPOTIFY_REDIRECT_URI).hostname == "localhost":
        typer.secho(
            "SPOTIFY_REDIRECT_URI uses 'localhost', which Spotify rejects; "
            "use a loopback IP such as http://127.0.0.1:8888/callback",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    state = secrets.token_urlsafe(16)
    url = authorize_url(
        client_id=settings.SPOTIFY_CLIENT_ID,
        redirect_uri=settings.SPOTIFY_REDIRECT_URI,
        state=state,
    )
    typer.echo(f"Open this URL and approve access:\n\n{url}\n", err=True)
    webbrowser.open(url)
    redirected_to = typer.prompt("Paste the full address your browser was redirected to", err=True)

    try:
        code = code_from_redirect(redirected_to, state=state)
        token, me = asyncio.run(_exchange_and_identify(code))
    except AuthorisationFailed as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    account = me.get("display_name") or me.get("id") or "unknown account"
    typer.echo(f"Authorised as {account} (product: {me.get('product', 'unknown')})", err=True)
    # The only line on stdout, so `python -m cli spotify-auth >> .env` works.
    print(f"SPOTIFY_REFRESH_TOKEN={token.refresh_token}", file=sys.stdout)
