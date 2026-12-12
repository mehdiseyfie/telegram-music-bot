"""Live smoke run of artist and track playlists: no Telegram, no database, and
nothing is created on Spotify. Uses the real Spotify, Deezer and ReccoBeats,
with an in-process cache.

    poetry run python -m scripts.similar_smoke artist:4Z8W4fKeB5YxbusRsdQVPb track:<id> --count 50

`--dump DIR` saves each gathered pool as JSON; `--replay DIR` ranks saved pools
again without a single request, to tune the scoring offline. `--explain`
prints how every artist scored.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import statistics
import time
from pathlib import Path

from app.catalog.similarity import SimilaritySources
from app.catalog.similarity.pool import CandidatePool
from app.catalog.similarity.ranking import rank, score_pool
from app.catalog.similarity.services import gather_pool
from app.integrations.deezer import create_deezer_client
from app.integrations.reccobeats import create_reccobeats_client
from app.integrations.spotify import SpotifyClient, create_spotify_client

SAMPLES = 5


class MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, expire: int | None = None) -> bool:
        self.store[key] = value
        return True

    async def delete(self, key: str) -> bool:
        return self.store.pop(key, None) is not None

    async def clear(self, namespace: str | None = None, key: str | None = None) -> int:
        return 0

    async def close(self) -> None:
        return None


async def gather(
    spotify: SpotifyClient, sources: SimilaritySources, seed: str, count: int
) -> CandidatePool:
    kind, _, value = seed.partition(":")
    if kind == "track":
        track = await spotify.get_track(value)
        artist_id, artist_name = track.artists[0].id, track.artists[0].name
        return await gather_pool(
            spotify=spotify,
            sources=sources,
            seed_artist_id=artist_id,
            seed_artist_name=artist_name,
            seed_track=track,
            count=count,
        )
    artist = await spotify.get_artist(value)
    return await gather_pool(
        spotify=spotify,
        sources=sources,
        seed_artist_id=artist.id,
        seed_artist_name=artist.name,
        seed_track=None,
        count=count,
    )


def report(pool: CandidatePool, count: int, *, explain: bool, took: float | None = None) -> None:
    tracks = rank(pool, count)
    artists = {t.artists[0].id for t in tracks if t.artists}
    title = pool.seed_track.name if pool.seed_track else pool.seed_artist_name
    timing = f"  ({took:.0f}s)" if took is not None else ""
    print(f"\n== {title}{timing}")
    print(
        f"   {len(tracks)}/{count} tracks, {len(artists)} artists "
        f"({len(artists) / max(1, len(tracks)):.0%} distinct)"
    )
    step = max(1, len(tracks) // SAMPLES)
    for track in tracks[::step][:SAMPLES]:
        print(f"   - {track.artist_name} -- {track.name}")
    if explain:
        print("   artist                    hop graph supp style  era  a.aud best  kept")
        by_artist: dict[str, list] = {}
        for s in score_pool(pool):
            by_artist.setdefault(s.artist, []).append(s)
        hops = {n.name: (n.hop, n.support) for n in pool.nodes}
        chosen = {t.id for t in tracks}
        for name, rows in sorted(
            by_artist.items(), key=lambda kv: -max((r.score or 0) for r in kv[1])
        ):
            first = rows[0]
            scores = [r.score for r in rows if r.score is not None]
            hop, support = hops.get(name, (0, 1.0))

            def fmt(value: float | None) -> str:
                return "  -  " if value is None else f"{value:.2f} "

            print(
                f"   {name[:24]:24} {hop:>3} {first.graph:.2f} {support:.2f} "
                f"{fmt(first.style)}{fmt(first.era)}{fmt(first.artist_audio)}"
                f"{fmt(max(scores) if scores else None)}"
                f"{sum(1 for r in rows if r.track.id in chosen):>3}/{len(rows)}"
            )
        best = [s.score for s in score_pool(pool) if s.score is not None]
        if best:
            print(f"   median score {statistics.median(best):.2f}")


async def live(
    seeds: list[str], count: int, pause: float, dump: Path | None, explain: bool
) -> None:
    cache = MemoryCache()
    spotify = create_spotify_client()
    sources = SimilaritySources(
        deezer=create_deezer_client(cache), reccobeats=create_reccobeats_client(cache), cache=cache
    )
    try:
        for number, seed in enumerate(seeds):
            if number and pause:
                # Spread the builds out: Spotify's rate limit is shared by the whole bot.
                await asyncio.sleep(pause)
            started = time.monotonic()
            pool = await gather(spotify, sources, seed, count)
            if dump is not None:
                dump.mkdir(parents=True, exist_ok=True)
                (dump / f"{seed.replace(':', '-')}.json").write_text(pool.model_dump_json())
            report(pool, count, explain=explain, took=time.monotonic() - started)
    finally:
        await spotify.close()
        await sources.close()


def replay(directory: Path, count: int, explain: bool) -> None:
    for path in sorted(directory.glob("*.json")):
        report(CandidatePool.model_validate_json(path.read_text()), count, explain=explain)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seeds", nargs="*", help="artist:<spotify id> or track:<spotify id>")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--pause", type=float, default=30.0, help="seconds between seeds")
    parser.add_argument("--dump", type=Path, help="save each gathered pool here")
    parser.add_argument("--replay", type=Path, help="rank the pools saved here, offline")
    parser.add_argument("--explain", action="store_true", help="show how each artist scored")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    if args.replay:
        replay(args.replay, args.count, args.explain)
    else:
        asyncio.run(live(args.seeds, args.count, args.pause, args.dump, args.explain))
