"""Search every offered genre live and report the ones Spotify has little for.

    python -m cli check-genres [--minimum 100]

Read-only: one or two searches per genre (both spellings of a hyphenated slug),
paced to stay clear of Development Mode's rate limit. Prune
`app/catalog/genres.py` from the "thin" list it prints.
"""

from __future__ import annotations

import asyncio

import typer

from app.catalog.genres import GENRES
from app.catalog.sources import genre_queries
from app.integrations.spotify import SpotifyClient, SpotifyRateLimited, create_spotify_client

PAUSE_SECONDS = 0.3


async def _available(spotify: SpotifyClient, query: str) -> int:
    while True:
        try:
            page = await spotify.search_tracks(query, limit=1)
        except SpotifyRateLimited as exc:
            typer.echo(f"  rate limited, waiting {exc.retry_after}s", err=True)
            await asyncio.sleep(exc.retry_after)
            continue
        return page.total if page.total is not None else len(page.items)


async def _check(minimum: int) -> list[tuple[str, int]]:
    spotify = create_spotify_client()
    thin: list[tuple[str, int]] = []
    try:
        for genre in GENRES:
            best = 0
            for query in genre_queries(genre):
                best = max(best, await _available(spotify, query))
                await asyncio.sleep(PAUSE_SECONDS)
            marker = "THIN" if best < minimum else "ok"
            typer.echo(f"{marker:4} {best:>8}  {genre}")
            if best < minimum:
                thin.append((genre, best))
    finally:
        await spotify.close()
    return thin


def check_genres(
    minimum: int = typer.Option(100, help="Fewer tracks than this counts as thin."),
) -> None:
    """Search every offered genre on Spotify and list the thin ones."""
    thin = asyncio.run(_check(minimum))
    typer.echo(f"\n{len(thin)} of {len(GENRES)} genres have fewer than {minimum} tracks:")
    for genre, total in thin:
        typer.echo(f"  {genre} ({total})")
