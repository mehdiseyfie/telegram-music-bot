# Telegram Music Bot

A Telegram bot that builds Spotify playlists from a genre, a mood, an artist or a
song. Persian and English.

- **Browse** genres and moods from the menu, or search songs and artists in inline
  mode: `@Ai_playlistmaker_bot shape of you`, `@Ai_playlistmaker_bot artist: Ebi`,
  `@Ai_playlistmaker_bot genre: iranian` -- in any chat.
- **Pick a size** (50 or 100 tracks). The playlist is built in the background on the
  bot's own Spotify account, and the link replaces the "building..." message.
- One build per user at a time, a per-user rate limit, and (optionally) only members
  of a Telegram channel may use it.

Built with aiogram 3, PostgreSQL (SQLAlchemy 2 async), Redis and httpx, laid out
after the [HackSoft styleguide](https://github.com/HackSoftware/Django-Styleguide);
[STYLEGUIDE.md](./STYLEGUIDE.md) has the rules.

## Running it locally

Needs Python 3.12+, [poetry](https://python-poetry.org/docs/) and Docker.

```bash
cp .env.example .env    # then fill in the secrets, see below
make install            # dependencies and the pre-push hook
make up                 # postgres and redis in docker
make migrate
make run                # long polling; Ctrl+C stops it
```

`make help` lists every target; `python -m cli --help` every management command.

`make up` creates the database and user from the `DB_*` values in `.env`, so the bot and
the container agree. Variables exported in your shell win over `.env` for both, so if
`make migrate` connects somewhere unexpected, check `env | grep -E '^(DB|CACHE)_'`.

### The secrets

- **`TELEGRAM_BOT_TOKEN`**: from [@BotFather](https://t.me/botfather). For inline
  mode, also send BotFather `/setinline`.
- **`SPOTIFY_CLIENT_ID` / `SPOTIFY_CLIENT_SECRET`**: create an app in the
  [Spotify dashboard](https://developer.spotify.com/dashboard) and add
  `http://127.0.0.1:8888/callback` under Redirect URIs (a loopback IP; Spotify rejects
  `localhost`).
- **`SPOTIFY_REFRESH_TOKEN`**: the bot creates every playlist on one Spotify account
  of its own. Run `python -m cli spotify-auth`, log in as that account (while the app
  is in Development Mode it needs Premium), and paste back the address your browser
  lands on. Run it again if the bot logs that the refresh token was rejected.
- **`CHANNEL_USERNAME`** (optional): users must be members of this channel. Make the
  bot an **administrator** of it, or every check fails and everyone is let in (the log
  says so). Empty, the default, turns the check off. For a public `@name` channel the
  join link is derived; a private channel (numeric id) also needs `CHANNEL_INVITE_LINK`.
- **`BOT_USERNAME`** (optional): the bot reads its own username from Telegram at
  startup. If you set it, it must match the token, or the bot refuses to start.

Telegram and Spotify are unreachable from some networks; `TELEGRAM_PROXY_URL` and
`SPOTIFY_PROXY_URL` take e.g. `socks5://127.0.0.1:1080`.

## Deploying

```bash
cp .env.example .env    # production values; DB_* and CACHE_PASSWORD create the services
docker compose up -d --build
docker compose logs -f bot
```

`docker-compose.yml` runs the bot, PostgreSQL and Redis. Migrations run first, in
their own one-shot service. Nothing is published on the host: the bot only makes
outgoing connections. The container's health is a heartbeat file the bot touches
every 30 seconds (`python -m cli healthcheck`).

Only one process may poll a bot token: stop any other instance before starting
this one.

## Management commands

| Command | Does |
| --- | --- |
| `run-bot` | Run the bot (long polling) |
| `migrate` / `makemigrations` | Apply / autogenerate migrations |
| `check-db` | Check the database is reachable |
| `reset-db` | Drop and recreate every table (local and test only) |
| `spotify-auth` | Log in as the bot's Spotify account, print the refresh token |
| `check-genres` | Search every offered genre on Spotify, list the thin ones |
| `fail-stuck-playlists` | Release builds left in flight (the bot also does this at startup) |
| `import-mysql` | Copy users from the legacy MySQL database (run at the cutover) |
| `healthcheck` | Exit non-zero unless the running bot's heartbeat is recent |

## Layout

```
app/
  bot.py              builds the Bot and Dispatcher; the only full router and middleware map
  errors.py           every exception becomes a message here
  exceptions.py       AppError: a broken rule, rendered in the user's language
  i18n/               t(), and the en / fa messages
  core/               settings, database, cache, rate limiter, jobs, logging, heartbeat
  integrations/spotify/   the Spotify Web API client, behind a protocol
  middlewares/        context, rate limit, user, channel membership
  users/  playlists/  catalog/  menu/  subscription/   the domains
cli/                  python -m cli <command>
alembic/              migrations
tests/
  unit/               no database
  component/          real postgres and redis, real dispatcher, fake Telegram and Spotify
  fakes/              RecordingSession, FakeSpotify, MockCacheBackend, FakeRateLimiter
```

## Tests and checks

```bash
make test       # throwaway postgres and redis, the whole suite, in parallel
make checks     # what CI runs: migration tree, table names, ruff, mypy
```

Component tests feed real Telegram updates through the real dispatcher and assert on
the Bot API calls it makes, with Spotify replaced by an in-memory fake.

## History

The bot was rewritten from a python-telegram-bot / MySQL code base in late 2026.
[docs/REVIEW.md](./docs/REVIEW.md) is the review of the old code, and
[docs/MIGRATION_PLAN.md](./docs/MIGRATION_PLAN.md) how each finding was resolved.

## License

MIT
