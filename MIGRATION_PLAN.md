# Migration plan: aiogram 3 + PostgreSQL, fast-project layout

Rewrite the bot on the layout and rules of `fast-project` (the HackSoft styleguide
adapted to async SQLAlchemy 2.0), with **aiogram 3** instead of python-telegram-bot
and **PostgreSQL** instead of MySQL.

The rewrite happens in place in this repository, on its own branch, one phase per PR.
The old packages (`bot_service/`, `database_service/`, `spotify_service/`,
`api_gateway/`) keep working until the last phase deletes them.

Versions checked on PyPI (2026-11-28): aiogram 3.34.0, SQLAlchemy 2.1.9,
asyncpg 0.32.0, httpx 0.29.0. Python 3.12, poetry, as in the template.

---

## 0. Decisions

**Status (2026-11-28): all six accepted as recommended.** D0 is done: `fix/review-batch-1..4`
were already in `main`, and `fix/review-batch-5` was fast-forwarded into it (`e851680`; the
old suite passes there, 109 passed, 1 xfailed). The rewrite branch `rewrite/aiogram-postgres`
starts from that commit. Local `main` is ahead of `origin/main` and has not been pushed.

| # | Decision | Chosen | Why |
|---|---|---|---|
| D0 | Merge `fix/review-batch-1..5` into `main` first? | **Yes** | The rewrite ports logic and tests from batch 5 (refresh-token auth, `/search`-only sourcing, chunked adds). Starting from `main` without them loses that work. |
| D1 | What to keep from the MySQL database? | **Users only** | Language choices are worth keeping. Old playlist rows store the URL as the id (#26) and have no source; the playlists themselves stay on the bot's Spotify account either way. |
| D2 | Channel-membership check when Telegram's API errors | **Fail open**, short cache | Today one API hiccup locks every user out (#18). |
| D3 | Polling or webhook | **Polling** | No public HTTPS endpoint, no nginx. Revisit only if horizontal scaling is needed. |
| D4 | Background jobs | **In-process runner now**, queue-friendly signatures | One process is enough for this load; moving to arq/taskiq later only changes the runner. |
| D5 | Hosting | **Outside Iran**, or with `TELEGRAM_PROXY_URL` / `SPOTIFY_PROXY_URL` | Both APIs are unreachable from Iran without a proxy (#8f). |

---

## 1. Target layout

```
app/
  bot.py                  builds Bot + Dispatcher; the only full router/middleware map
  constants.py
  exceptions.py           AppError: transport-agnostic (i18n key + params), no aiogram import
  i18n/                   __init__.py (t(key, lang, **params)), en.py, fa.py
  core/
    config.py             pydantic-settings, ENV_FILE, MODEL_MODULES
    database/             base.py (SQLBase, id types), session.py (Database), exceptions.py
    cache.py              CacheBackend protocol + RedisBackend
    context.py            ContextVars (update_id, telegram_id) + logging filters
    jobs.py               JobRunner: bounded background tasks, graceful shutdown
    logger.py
    utils.py
  integrations/
    spotify/
      client.py           SpotifyClient protocol + HttpxSpotifyClient
      auth.py             refresh-token auth with a lock (one refresh at a time)
      schemas.py          Track, Artist, SearchPage, SpotifyPlaylist (tolerant pydantic models)
      exceptions.py       SpotifyAuthError, SpotifyRateLimited, SpotifyUnavailable
  middlewares/            context, rate_limit, user, subscription (cross-domain, bot-wide)
  menu/                   handlers.py, callbacks.py, views.py   (/start, /menu, main menu)
  users/                  models, queries, selectors, services, exceptions, handlers, callbacks, views
  catalog/                genres.py, moods.py, services.py (find_tracks), selectors.py (inline search),
                          handlers.py (genre pages, mood menu, inline mode), callbacks.py, views.py
  playlists/              models, queries, selectors, services, jobs.py, exceptions,
                          handlers, callbacks, views
cli/                      run-bot, migrate, makemigrations, check-db, reset-db,
                          spotify-auth, fail-stuck-playlists, import-mysql
alembic/
tests/
  unit/                   no database, no bot
  component/              real postgres, real Dispatcher, updates in → Bot API calls out
  fakes/                  FakeSpotify, MockCacheBackend, RecordingSession
STYLEGUIDE.md             the template's guide, adapted (section 3)
```

### Template layers → bot layers

| fast-project | bot |
|---|---|
| `apis.py` | `handlers.py`: parse input, open one transaction, call one service/selector, render a view |
| request schema | `callbacks.py`: `CallbackData` classes with short prefixes |
| response schema + `from_orm` | `views.py`: functions returning `(text, reply_markup)`; all text through `t()` |
| `app/api.py` | `app/bot.py` |
| `Depends(get_db)` / `dependency_overrides` | `dp["database"]`, `dp["cache"]`, `dp["spotify"]`, `dp["jobs"]` → handler kwargs; tests put fakes in the same slots |
| `security/` (JWT, roles) | removed; Telegram identity + `user` / `subscription` / `rate_limit` middlewares |
| `RequestIdFilter`, `CallerFilter` | `update_id` and `telegram_id` ContextVars set by the `context` middleware |
| `health.py` | none in polling mode; Docker healthcheck reads a heartbeat file (Phase 7) |

---

## 2. Domain model (PostgreSQL)

Constraint names live in `models.py` as constants, as in the template.

### users
| column | type | notes |
|---|---|---|
| `id` | `UserId` (uuid) | `users_pk` |
| `telegram_id` | bigint | `users_telegram_id_uc` |
| `username` | varchar(32), null | Telegram's own limit |
| `language` | varchar(2) | check `users_language_valid`: `en`, `fa` |
| `created_at`, `updated_at` | timestamptz | `TimestampMixin` |

- `register_user(*, session, telegram_id, username, language_code) -> User`:
  `INSERT ... ON CONFLICT (telegram_id) DO UPDATE SET username = EXCLUDED.username RETURNING *`.
  One statement, no race, no `IntegrityError` handling. The language comes from
  `language_code` (`fa*` → `fa`, else `en`) and is set on insert only.
  (`DO UPDATE` rather than `DO NOTHING`, so `RETURNING` always yields the row.)
- `change_language(*, session, user_id, language) -> User`: `UPDATE ... RETURNING`; no row → `UserNotFoundError`.
- `get_user_by_telegram_id(*, session, telegram_id)` selector.

### playlists
| column | type | notes |
|---|---|---|
| `id` | `PlaylistId` (uuid) | `playlists_pk` |
| `owner_id` | `UserId` | FK `users.id` on delete cascade |
| `status` | varchar(16) | check: `pending`, `building`, `ready`, `failed` |
| `source_type` | varchar(16) | check: `genre`, `mood`, `artist`, `track` |
| `source_value` | varchar(100) | genre slug, mood key, or Spotify id |
| `requested_count` | smallint | check: `50`, `100` |
| `title` | varchar(100), null | known once built |
| `spotify_id` | varchar(64), null | `playlists_spotify_id_uc`; set when `ready` (fixes #26). The URL is a `@property`. |
| `track_count` | integer | default 0 |
| `error_code` | varchar(50), null | set when `failed` |
| `created_at`, `updated_at` | timestamptz | |

Indexes:
- `playlists_one_in_flight_per_owner`: **unique partial index** on `(owner_id) WHERE status IN ('pending', 'building')`.
  The database refuses a second build for the same user while one is running. That fixes the
  double-click duplicate playlists, and per template §7 it holds under concurrency.
- `playlists_listing_idx` on `(owner_id, created_at DESC, id DESC)`, for a future "my playlists" screen.

### playlist_tracks
`(playlist_id, position)` primary key; `spotify_track_id`, `name`, `artist`, `album`,
`duration_ms`. FK to `playlists.id` on delete cascade. Inserted in the same transaction
that marks the playlist `ready` (fixes the non-atomic writes in #26).

---

## 3. Rules that differ from the template

Write these into the bot's `STYLEGUIDE.md`.

1. **`AppError` knows nothing about the transport.** It carries an i18n key and params.
   The template's `AppException` extends `HTTPException`, so its services depend on FastAPI;
   don't copy that. The Dispatcher's error handler renders `AppError` with `t(key, lang)`,
   and logs everything else and sends a generic message (fixes #17).
2. **Services take plain keyword arguments and return models.** They also receive the
   integration clients they need (`spotify: SpotifyClient`), never a module-level global.
3. **A transaction is never held across a Spotify call.** Handlers, jobs and CLI commands open
   transactions, as in the template, but a slow external call goes between two short
   transactions, never inside one (the lesson from #3 and the batch-3 finding).
4. **Every `CallbackData` fits in 64 bytes.** A unit test packs each class with its longest
   realistic values and asserts the length.
5. **All user-visible text goes through `t()`.** A unit test asserts `en` and `fa` have the
   same keys and the same `{placeholders}`.
6. **`parse_mode=HTML` by default, and Spotify-provided text is always `html.escape`d** in views.
   A track called `<3` must not break a message.
7. **Long work goes to a job.** A handler answers within a second: it records the request,
   says "building…", and submits a job.

---

## 4. Phases

Each phase is one PR, and ends with `make checks` and `make test` green.

### Phase 0: Prep
- D0–D5 decided; `main` up to date; branch `rewrite/aiogram-postgres`.
- **Done when** the branch exists and the decisions are recorded at the top of this file.

### Phase 1: Scaffold from the template (no features), done 2026-11-28

**What landed, and how the legacy code coexists until Phase 7:**
- The legacy pieces moved aside so the new layout could take their names:
  - `tests/` → `tests_legacy/` (its own `pytest.ini`)
  - `alembic/` + `alembic.ini` → `alembic_legacy/` + `alembic_legacy.ini`
  - the pip venv `.venv` → `.venv-legacy` (gitignored)
  - The legacy suite still passes: `make test-legacy`, 109 passed, 1 xfailed.
- Ruff excludes the legacy files. mypy checks only `app` and `cli`.
- `.env` is shared with the legacy bot, whose `DB_*` names point at MySQL. Until Phase 7 the new bot
  needs `DATABASE_URL` set explicitly; `.env.example` has the block.
- Deviations from the steps below:
  - No `app/core/utils.py`: `Database` and the cache are created once at startup and stored on the
    dispatcher, so the template's `get_db` / `get_cache` caches (and `async_lru_cache`) aren't needed.
  - The DB user setting is `DB_USER` (the bot's existing name), not the template's `DB_USERNAME`.
  - `python` is `>=3.12,<3.16` (aiogram 3.34's own range) and typer is 0.29 (0.16 emits click 8.5
    deprecation warnings).
- Checks: `make checks` is green and `make test` passes 21 tests, including `/start` through `feed_update`.
  Smoke-tested against the dev Postgres: `cli migrate`, `cli check-db`, and `cli run-bot` refusing
  to start without a token.
- **Host issue, not the project:** snap Docker's AppArmor profile denies `docker stop`/`rm` on this
  machine (`apparmor="DENIED" ... signal=kill peer="snap.docker.dockerd"`), so containers from
  `make up` / `make test` can't be removed and the next `make test` fails on the container name.
  `sudo snap restart docker` clears the stuck containers but not the cause: every container
  started afterwards is stuck again (seen again 2026-12-01). The lasting fix is Docker Engine from
  Docker's apt repository instead of the snap.

**Original steps:**
- Copy from fast-project: `pyproject.toml` (poetry, ruff, mypy, pytest settings), `Makefile`,
  `app/core/{config,database,cache,logger,utils}.py`, `cli/`, `alembic/` (async env, timestamp ids),
  `scripts/{check_migrations,run_test}.*`, `.github/workflows/ci.yml` (add a redis service),
  `docker-compose.dev.yml` (postgres + redis), `tests/conftest.py` (per-worker schema).
- Drop `security/`, `widgets/`, `health.py`, prometheus, CORS, `asgi-correlation-id`, uvicorn, gunicorn.
- Fix the template issues while copying:
  - `AppException(HTTPException)` → `AppError(Exception)` (rule 1).
  - `RedisBackend.clear`: `SCAN` instead of `KEYS`; pass the namespace as a Lua argument, not via an f-string.
  - `async_lru_cache`: guard against two concurrent first calls (an `asyncio.Lock` per key).
  - Stale comments about a Postgres-backed cache; unused `STORAGE_LOCAL_ROOT`.
- Settings: `TELEGRAM_BOT_TOKEN` (`SecretStr`), `BOT_USERNAME`, `CHANNEL_USERNAME`, `CHANNEL_INVITE_LINK`,
  `SPOTIFY_CLIENT_ID/SECRET/REDIRECT_URI/REFRESH_TOKEN`, optional `TELEGRAM_PROXY_URL` / `SPOTIFY_PROXY_URL`,
  `RATE_LIMIT_CALLS/WINDOW`, `PLAYLIST_BUILD_CONCURRENCY`. This moves the hard-coded handles out of the code (#28).
- `app/bot.py` with `Bot(default=DefaultBotProperties(parse_mode=ParseMode.HTML))`; `cli run-bot`
  calls `dp.start_polling(bot)`, which handles updates as concurrent tasks by default
  (fixes the one-update-at-a-time stall).
- `tests/fakes/RecordingSession`: an aiogram `BaseSession` that records every Bot API call and
  returns canned results. Component tests then run `await dp.feed_update(bot, update)`.
- **Done when** a placeholder `/start` replies through `feed_update` in a component test, and CI is green.

### Phase 2: Users, context, i18n, errors, main menu, done 2026-12-01

**What landed:**
- `users/`:
  - Model, migration `20261130220152_create_users`, `register_user` (one `INSERT ... ON CONFLICT
    DO UPDATE ... RETURNING`; never touches `language`), and `change_language`.
  - `UserContext` cache helpers that treat any redis failure as a miss.
  - The language picker (`/language` and the menu button).
- `i18n/` (`Language`, `t`, `language_from_telegram`), the `context` and `user` middlewares,
  `app/errors.py` (`on_error`), and the main menu (`/start`, `/menu`, the Home button).
- Checks:
  - `make checks` is green and `make test` passes 89 tests. The migration upgrades, downgrades
    and upgrades again, and `alembic check` finds no drift.
  - Tests cover the cases named below, plus: legacy buttons, inaccessible messages,
    "message is not modified", a redis outage, a database outage during registration, and
    an exception never leaking its text.

**Deviations from the steps below:**
- **Router factories.** Every handlers module exposes `create_router()` instead of a module-level
  `router`. aiogram attaches a router to exactly one parent, so a module-level router breaks the
  second dispatcher built in a process (every test builds one). The Phase 1 tests passed only
  because xdist spread them across workers.
- **`menu/fallback.py`**, included last: plain text gets the main menu, and any unrecognised button
  is answered and leads back to the menu. That covers the buttons on messages the legacy bot already
  sent, which would otherwise spin forever after the cutover.
- **Placeholder alerts.** The Songs / Artists / Moods / Genres buttons answer with a
  `menu.coming_soon` alert until Phases 4–5 replace that handler.
- **Message keys.** Only the keys in use were ported (`menu.*`, `language.*`, `errors.*`); the
  legacy `LANGS` strings arrive with the features that use them.
- **`app/core/telegram.show_in_place`** edits the pressed message, or sends a new one when
  Telegram won't allow the edit.
- **No `users/selectors.py` yet.** Nothing reads users outside the upsert; Phase 4's job adds
  the first selector.
- **Ruff.** `app/i18n/fa.py` ignores RUF001: Persian letters aren't Latin look-alikes there.

**Original steps:**
- `users/` domain (section 2) + migration; `i18n/` (port `LANGS`, add the missing keys from #16).
- Middlewares:
  - `context`: sets the ContextVars for logging.
  - `user`: injects `user: UserContext(id, language)`. Reads `user:{telegram_id}` from the cache,
    and on a miss runs `register_user` in its own short transaction and caches the result for 10 min.
    The `change_language` handler deletes the key **after** its transaction commits
    (the stale-cache bug in #5 must not come back).
- Error handler (rule 1). `menu/`: `/start`, `/menu`, the language picker, `lang` callback.
- Tests:
  - unit: i18n parity, callback lengths, `register_user` query compile.
  - component: second `/start` doesn't duplicate the user, a language choice persists and
    survives a cache miss, a new user's language follows `language_code`, unknown errors get the generic reply.
- Resolves #3, #4, #5, #15, #17 and the literal-asterisks finding by construction.

### Phase 3: Spotify integration + catalog, done 2026-12-01

**What landed:**
- `integrations/spotify/`:
  - The `SpotifyClient` protocol and `HttpxSpotifyClient` (httpx 0.29 with socks, no spotipy).
  - `RefreshTokenAuth`: one locked refresh at a time; refreshes a minute before expiry; follows a
    rotated refresh token.
  - Tolerant schemas. `Page` keeps only the items that parse, so a `null` or malformed item costs
    that item, not the page.
- Failure policy:
  - 401 → refresh once and retry.
  - 429 → wait once if `Retry-After` ≤ 5 s, else `SpotifyRateLimited`.
  - 5xx and network errors → two retries with backoff, for GETs only.
  - 404, or a 400 on an id lookup → `SpotifyNotFound`.
  - Ids are percent-encoded into the path.
- `catalog/`: `Mood`, `SourceType`, `search_tracks` (ported), `find_tracks` → `TrackSelection`,
  `UnknownChoiceError`, and the inline selectors (1 h cache keyed by a hash of the normalised query).
- CLI:
  - `cli spotify-auth`: paste-back flow, no local server; state check; only the token line on stdout.
  - `cli check-genres`: the live genre report.
- Wiring: `create_dispatcher(..., spotify=...)` and `dp["spotify"]`; `run_polling` builds the client
  and closes it.
- Checks: `make checks` is green and the full suite passes 148 tests.
  - The unit tests run the client against a scripted `httpx.MockTransport` (token, 401, 429,
    5xx, network, chunking, path encoding) and the catalog against `FakeSpotify`.

**Checked live (read-only, the bot's own credentials):**
- `check-genres`: Spotify reports at most 100 per search, and 91 of 126 genres hit that cap.
  The 28 genres with fewer than 50 tracks were removed; the list is in `app/catalog/genres.py`.
  - Some removed ones are popular genres the artist-genre filter barely matches (reggaeton,
    salsa, bossa nova, drum and bass). Bringing them back needs a better query, not just the slug.
  - Kept at 50–99: iranian (51), detroit-techno, honky-tonk, tango, power-pop, sertanejo, kids.
- Development Mode returns artists with **no `genres` and no `followers`** (checked on
  Radiohead), so a track-based playlist is in practice the seed plus that artist's tracks.
  - Phase 5's inline artist results can't show a follower count.
  - Artist search with `limit=1` can rank a related artist first; `limit=5` had the right one first.

**Deviations:**
- `scripts/spotify_auth.py` (legacy, spotipy) stays until Phase 7 with the rest of the legacy code;
  `cli spotify-auth` replaces it for the new bot.
- The bot now refuses to start without the three Spotify settings (`settings.require`), as it
  already did without a token.

**Original steps:**
- `integrations/spotify/`:
  - One `httpx.AsyncClient` with timeouts and an optional proxy.
  - `auth.py` ports `RefreshTokenAuth`: refresh on expiry, under an `asyncio.Lock`.
  - On 401, refresh once and retry. On 429, honour `Retry-After` up to a cap, then raise
    `SpotifyRateLimited`. Retry 5xx for GETs only (the lesson of #19).
  - Only the endpoints the bot uses: token refresh, `GET /search`, `GET /tracks/{id}`,
    `GET /artists/{id}`, `POST /me/playlists`, `POST /playlists/{id}/items` (chunks of 100).
  - `schemas.py`: `extra="ignore"`, optional `followers` and `images` (fixes the inline `art:` crash in #16).
- `cli spotify-auth` replaces `scripts/spotify_auth.py`.
- `catalog/`: port `search_tracks`, `genre_queries`, `_field_query`, `MOOD_QUERIES`;
  `find_tracks(*, spotify, source_type, source_value, count) -> TrackSelection(tracks, title)`.
  The song source keeps its seed track, so it isn't fetched twice (batch-5 finding).
  Inline-search selector with a 1 h cache through `CacheBackend`.
- Prune `genres.py` against live search results (the batch-5 #2 finding, *needs a live check*).
- Tests:
  - unit, client: with `httpx.MockTransport` (refresh, 401 retry, 429, chunking).
  - unit, catalog: against `FakeSpotify`, porting the intent of `tests/test_spotify.py`.
- Resolves #1, #2, #11, #14, #20 and #21 (one client, async, no spotipy).

### Phase 4: Playlists + jobs, done 2026-12-01

**What landed:**
- `playlists/`:
  - Models and migration `20261130223458_create_playlists`: every constraint named,
    `playlists_one_in_flight_per_owner` as a partial unique index, and the keyset listing index.
    It upgrades, downgrades and upgrades again, and `alembic check` finds no drift.
  - Services: `request_playlist`, `start_building`, `complete_playlist`, `fail_playlist`,
    `fail_stuck_playlists`. Every status change is one `UPDATE ... WHERE status IN (...) RETURNING`.
  - Callbacks `ChooseSizeCB` (`ps:`) and `BuildCB` (`pb:`), plus views and handlers.
  - The job `build_playlist(request: BuildRequest)`.
- `core/jobs.py` `JobRunner`, and `core/telegram.edit_or_send` (`show_in_place` now returns where
  the screen ended up).
- `catalog.validate_source`: offline checks for a genre, a mood, or a 22-character Spotify id.
- `run_polling` uses an `AsyncExitStack`, so shutdown runs in reverse: jobs (up to 30 s) → cache →
  database → Spotify → bot session. At startup it fails every build left in flight.
- `cli fail-stuck-playlists --minutes 15`.
- Checks: `make checks` is green, the full suite passes 203 tests, and the playlist and job tests
  passed 6 repeated runs.
  - The `cli run-bot` smoke test (fake token, dev Postgres) failed a planted `building` row as
    `interrupted` at startup, then shut down cleanly when Telegram refused the token.

**Deviations from the steps below:**
- **No `IntegrityError` translation.** `request_playlist` uses `INSERT ... ON CONFLICT (owner_id)
  WHERE status IN (...) DO NOTHING RETURNING`. No row back means `PlaylistInFlightError`, raised by
  the service itself. That keeps the rule in the service and leaves the transaction usable.
- **The sweep at startup fails every in-flight build** (`older_than=0`): jobs live in the process,
  so nothing from a previous run can still be building. The CLI command keeps the 15-minute default.
- **`BuildRequest`** carries the chat and message ids and the user's language, so the job needs no
  user lookup. As a result there is still no `users/selectors.py`, and no `playlists/selectors.py`.
- **Size picker.** `ChooseSizeCB` is the "how many tracks?" step and `BuildCB` the build (the
  plan's `CountCB`). Phase 5's genre/mood/inline screens lead into `ChooseSizeCB`.
- **Nothing reaches this flow from the menu yet.** The Songs / Artists / Moods / Genres buttons still
  show "coming soon" until Phase 5.
- **Error codes**: `no_tracks`, `unknown_choice`, `rate_limited`, `spotify_unavailable`, `error`, and
  `interrupted` (from the sweep), each with its own message.
  - A failure after the Spotify playlist was created logs that playlist's id at ERROR for manual
    clean-up (#11).

**Original steps:**
- `playlists/` domain (section 2) + migration. `core/jobs.py`: a semaphore-bounded runner that keeps
  task references, logs failures, and waits for running jobs on shutdown (with a timeout).
- Flow:
  1. **Handler** (`CountCB(source_type, source_value, count)`): opens a transaction and runs
     `request_playlist(...)`, which inserts a `pending` row. It translates
     `playlists_one_in_flight_per_owner` into `PlaylistInFlightError`, edits the message to
     "building…", and submits the job.
  2. **Job** `build_playlist(*, database, spotify, bot, playlist_id, chat_id, message_id)`:
     - tx 1: `pending → building` (`UPDATE ... WHERE status='pending' RETURNING`; no row → exit, which makes the job idempotent).
     - no tx: `find_tracks`, then create the Spotify playlist and add its items.
     - tx 2: insert the tracks and set `ready` with `spotify_id`, `track_count` and `title`, atomically.
     - Then edit the user's message with the result, in the user's language.
  3. **On any error:** set `failed` with an `error_code` and tell the user. If the Spotify playlist
     already exists when tx 2 fails, log its id for manual cleanup (unfollow is unverified in Development Mode, #11).
  4. **No tracks found:** set `failed` (`no_tracks`), create nothing on Spotify.
- `cli fail-stuck-playlists`, also run at startup: sets playlists left in `pending`/`building` by a
  restart (older than N minutes) to `failed`, which releases the in-flight lock.
- Component tests: the full flow with `FakeSpotify`, a second request while one is in flight is refused,
  a failure in the middle leaves `failed` and no track rows, the fewer-tracks-found message, and the job's idempotency.
- Resolves #26 and the stall and duplicate-playlist findings; narrows #11.

### Phase 5: Browsing and inline mode, done 2026-12-01

**What landed:**
- `catalog/handlers.py`:
  - Songs and Artists open inline search in the current chat.
  - Moods lists the six moods.
  - Genres shows 15 per page, 3 per row, with Previous/Next (`GenrePageCB`, `gp:`) and a
    "search genres" button.
  - Every path ends at the size picker (`ChooseSizeCB`). The "coming soon" placeholder and
    `menu.coming_soon` are gone.
- Inline mode:
  - Prefixes: no prefix or `song:` → songs, `artist:` → artists, `genre:` → genres. The legacy
    `son:`, `trk:` and `art:` still work.
  - Each search button's text comes from the same table as the parser (`inline.SWITCH_TEXT`),
    with a test that they agree.
  - Results answer with `is_personal=True`. Queries shorter than 2 characters don't reach Spotify,
    and genre search never does.
- `on_error` answers a failed inline query with an empty, briefly cached result, so the spinner ends.
- Checks: `make checks` is green and the full suite passes 247 tests. One test taps the whole path,
  menu → mood → size → ready playlist, through the real dispatcher, database and job runner.

**Deviations from the steps below:**
- **Inline results carry deep links, not callback buttons.** `t.me/<bot>?start=t_<id>` (also
  `a_`, `g_`, `m_`), handled by `/start <payload>` → size picker.
  - An inline result can be posted into any chat. Whoever taps a callback button there may never
    have started the bot, which then can't write to them. A deep link always opens the private
    chat, starting the bot if needed.
  - That replaces the plan's "typed `CallbackData` button" on results. A stale or unknown payload
    shows the main menu.
- **Result ids** are `t:<id>`, `a:<id>`, `g:<slug>`, as planned.
- **Artist results** say "Artist" rather than a follower count, because Development Mode returns
  none (Phase 3 finding).
- **Not checked live:** inline mode against real Telegram. It needs inline mode enabled for the bot
  in @BotFather (`/setinline`) and the bot running with the real token, so it belongs to the
  Phase 8 smoke test.

**Original steps:**
- Genre pages, mood menu and the "search song/artist" prompts, as `catalog/` handlers and views.
  Every label goes through i18n (no more hard-coded English).
- Inline mode:
  - Result ids `t:{id}`, `a:{id}`, `g:{slug}`, each carrying a typed `CallbackData` button.
  - The genre-index bug and the `join`/`error` ids leaking into playlist creation go away.
  - Answers use `is_personal=True`, so Telegram doesn't serve a member's cached results to a non-member.
  - The prefixes in the instructions match the handler (`trk:` vs `son:`, #16).
- Drop `ChosenInlineResultHandler` (needs inline feedback; the result buttons already cover it)
  and the duplicate inline handler (#24).
- Every callback is parsed by `CallbackData` with enum/`Literal` fields, so unknown values are
  rejected before any handler runs (#27).

### Phase 6: Rate limit + subscription middlewares, done 2026-12-01

**What landed:**
- `core/ratelimit.py`: the `RateLimiter` protocol and `RedisRateLimiter`, a sliding window kept in
  one Lua script so the check is atomic. It allows exactly `limit`, never records blocked requests,
  and gives every request its own member. `first_warning` is a `SET NX EX`.
- `middlewares/rate_limit.py`, between `context` and `user`:
  - An update over the limit is dropped; the handler never runs.
  - Messages get one warning per cooldown in the user's Telegram language.
  - Every blocked button press is still answered, so it stops spinning.
  - Inline queries have their own budget (`RATE_LIMIT_INLINE_CALLS`, 60 per window).
  - If the limiter fails, updates go through.
- `subscription/` (`membership.is_member`, `CheckMembershipCB` = `sub`, join prompt view, the
  "I've joined" handler) and `middlewares/subscription.py`, after `user`:
  - Answers are cached: 10 min for members, 30 s for non-members.
  - On a Telegram error, the last answer seen in the past day stands; with none, the user is let
    through (D2).
  - Restricted users who are still in the channel count as members.
  - A non-member gets the prompt as a message, as an in-place edit with exactly one callback
    answer, or (inline) as an empty answer with a "join" button that opens `/start join`.
  - The gate is registered only when `CHANNEL_USERNAME` is set; `create_dispatcher(channel=...)`.
- One redis client (`create_redis`) is shared by the cache and the rate limiter, and closed once.
- Checks: `make checks` is green and the full suite passes 277 tests.
  - `RedisRateLimiter` is tested against real redis (`TEST_REDIS_URL`; `make test` starts it on
    64218, and CI has it as a service).
  - The middlewares are tested through the real dispatcher with `FakeRateLimiter` (same rules,
    controllable clock).

**Deviations from the steps below:**
- **Fail-open logging.** The bot must be an administrator of the channel for `getChatMember` to
  work. Until it is, every check errors and everyone is let through. That is visible as a
  "membership check failed" warning per check, not as an outage.
- **Rate-limit warnings** use the user's Telegram `language_code`, because the limiter runs before
  the `user` middleware, by design.
- **Tests.** The test env turns the gate off (`CHANNEL_USERNAME=""`); the gate's own tests build a
  gated dispatcher with `make_dispatcher(channel=...)`.

**Original steps:**
- `rate_limit`, async Redis, one pipeline per update:
  - Commands: `ZREMRANGEBYSCORE`, `ZADD` (member `"{ts}:{uuid}"`), `ZCARD`, `EXPIRE`.
  - Over the limit, the update is **dropped**: the handler isn't called.
  - The user is warned at most once per cooldown (`SET NX EX`).
  - If Redis is down, the limiter fails open.
  - Covers messages, callbacks and inline queries (#6 and its off-by-one finding).
- `subscription`: `get_chat_member` with a cache: 10 min for members, 30 s for non-members.
  - Skipped for the "check again" callback.
  - On a Telegram API error, it uses the last known answer, otherwise fails open (D2).
  - Each callback is answered exactly once (#18).
- Component tests for both, including "Redis down" and "Telegram API error".

### Phase 7: Ops and cleanup, done 2026-12-01

**What landed:**
- **`Dockerfile`**: multi-stage, non-root (uid 10001), JSON logs by default,
  `HEALTHCHECK python -m cli healthcheck`, `CMD python -m cli run-bot`. It builds (229 MB) and runs.
- **`docker-compose.yml`**: `migrate` (one-shot) → `bot`, plus `postgres` and `redis`.
  - Nothing is published on the host, and Redis keeps nothing on disk.
  - `DB_USER`, `DB_PASSWORD`, `DB_NAME` and `CACHE_PASSWORD` are required (`${VAR:?}`); compose
    refuses to start rather than run Redis without a password.
  - `docker compose config` validates.
- **Health**: `app/core/heartbeat.py` (the bot touches `HEARTBEAT_FILE` every 30 s from its event
  loop) and `cli healthcheck` (unhealthy after three missed beats).
- **`cli import-mysql --mysql-url ...`** (or `LEGACY_MYSQL_URL`), using `pymysql`:
  - Copies users only, keeping their uuids and languages.
  - Unreadable languages fall back to English; rows without a usable Telegram id are counted and
    skipped.
  - `ON CONFLICT DO NOTHING`, so it can run again, and anyone who reached the new bot first keeps
    their row.
- **Deleted**:
  - The packages `bot_service/`, `database_service/`, `spotify_service/`, `api_gateway/`, and
    `loadtests/`, `tests_legacy/`, `alembic_legacy/` with `alembic_legacy.ini`.
  - The root modules `config.py`, `logging_config.py`, `run.py`, `db_test.py`.
  - `nginx.conf`, `logstash.conf`, `requirements*.txt`, `scripts/spotify_auth.py`.
  - The ruff excludes and the `test-legacy` target that existed for them.
- **New `README.md` and `STYLEGUIDE.md`.** `REVIEW.md` is marked closed, pointing here and at
  `826adfb`, the last commit with the legacy code. `.env.example` is rewritten for the new bot.
- Checks: `make checks` is green and the full suite passes 293 tests.

**Deviations from the steps below:**
- **`.venv-legacy/`** (the old pip virtualenv) is still on disk and still gitignored. Nothing
  uses it any more; delete it when convenient.
- **Not run end to end:** `docker compose up`. It needs the real token and production values in
  `.env`, and this machine's snap Docker can't stop the containers afterwards. That is Phase 8's
  first step.
- **The local `.env` still has the legacy shape** (MySQL `DB_*`, no `CACHE_*`). It must be
  rewritten from `.env.example` before the new bot runs from it (Phase 8).

**Original steps:**
- `Dockerfile` from the template (non-root, multi-stage). `CMD python -m cli run-bot`.
  The healthcheck reads a heartbeat file that the bot touches every 30 s.
- `docker-compose.yml`: bot + postgres + redis only. `restart: unless-stopped`, no published DB ports (#8, #9).
- `cli import-mysql --mysql-url ...` (D1): copies users, keeping their uuids and languages, and
  ignores playlists unless asked. Idempotent through `ON CONFLICT (telegram_id) DO NOTHING`.
- Delete: `bot_service/`, `database_service/`, `spotify_service/`, `api_gateway/`, `nginx.conf`,
  `logstash.conf`, `loadtests/` (it targets HTTP endpoints that never existed), `config.py`,
  `logging_config.py`, `run.py`, `db_test.py`, `requirements*.txt`, `pytest.ini`,
  `bot_service/bot/handlers/README.md`, and the old `alembic/versions/953ba1510121_initial_migration.py`.
- Rewrite `README.md`; add `STYLEGUIDE.md`; close `REVIEW.md` with a pointer to this plan.
- Resolves #8, #9, #10 (nothing left to leak), #12, #13, #19 (gateway gone), #22, #24, #25, #28.

### Phase 8: Cutover
1. Provision Postgres and Redis on the target host (D5), set the env vars, `cli migrate`.
2. `cli import-mysql` against a snapshot of the old database.
3. Stop the old bot. A bot token allows one `getUpdates` consumer, so never run both.
4. Start the new one; smoke test: `/start`, language switch, one playlist per source type, inline search,
   a non-member account.
5. Keep the MySQL snapshot until the new bot has run cleanly for a week.

---

## 5. REVIEW.md → phase

| Item | Phase | | Item | Phase |
|---|---|---|---|---|
| #1 Spotify user auth | 3 | | #15 user creation race | 2 |
| #2 restricted endpoints | 3 | | #16 inline bugs, i18n keys | 2, 3, 5 |
| #3 session leak | 2 | | #17 no error handler | 2 |
| #4 cached coroutine | 2 | | #18 membership check | 6 |
| #5 language lost | 2 | | #19 gateway retries | 7 (deleted) |
| #6 rate limiter | 6 | | #20 retry/cache helpers | 3 (deleted) |
| #7 one DB URL | 1 | | #21 duplicated modules | 3, 7 |
| #8 deployment | 7, 8 | | #22 logging | 1 |
| #9 exposed ports | 7 | | #23 tests | every phase |
| #10 committed secrets | 7 | | #24 dead code | 5, 7 |
| #11 chunking, orphans | 3, 4 | | #25 requirements | 1 |
| #12 entrypoint | 1 | | #26 playlist data | 4 |
| #13 printed password | 7 | | #27 callback validation | 5 |
| #14 sync calls in async | 3 | | #28 code quality | 1, 5 |

Findings from the 2026-11-28 review that aren't in REVIEW.md:
- Sequential update processing: Phase 1.
- Inline genre ids: Phase 5.
- Literal asterisks: Phase 1/2.
- Duplicate playlists: Phase 4.
- Inline cache bypass: Phase 5.
- Hard-coded English: Phases 2 and 5.
- Silent plain-text messages: Phase 2, where the `menu` fallback answers any text with the main menu.
