# Style Guide

The rules this bot follows, and why. It is the
[HackSoft Django Styleguide](https://github.com/HackSoftware/Django-Styleguide)
by way of a FastAPI adaptation, with Telegram in place of HTTP: **a handler is a
contract, a service is a decision, a selector is a question, and a query is SQL.**

---

## 1. One shape per domain

```
app/playlists/
    models.py       tables, columns, constraints
    queries.py      statement builders; execute nothing
    selectors.py    reads (optional until there is one)
    services.py     writes and business rules
    exceptions.py   the domain's AppError subclasses
    callbacks.py    typed callback data: what a button may say
    views.py        text and keyboards: what a screen looks like
    handlers.py     create_router(): the Telegram side
    jobs.py         background work (optional)
```

A file name says what is inside before you open it, and a reviewer knows where a
change should have gone. Infrastructure lives in `app/core/`, third-party APIs in
`app/integrations/`, cross-domain middlewares in `app/middlewares/`.

## 2. Handlers are thin

A handler parses its input (a filter, a `CallbackData`), opens **one** short
transaction, calls **one** service or selector, renders a view and shows it. An
`if` about the domain belongs in a service. Handler modules export a
`create_router()` factory, never a module-level router: aiogram attaches a router
to exactly one parent, so each dispatcher (and each test) needs fresh ones.

`app/bot.py` is the only module that includes routers and registers middlewares.

## 3. Services own the rules

A service takes a `session` and plain keyword-only arguments, does one thing, and
raises an `AppError` subclass when a rule is broken. It never imports aiogram and
never sends a message, so a handler, a job, a CLI command or a test can call it.
Clients it needs (`spotify: SpotifyClient`) are arguments, never module globals.

## 4. Transactions belong to handlers, jobs and CLI commands -- and are short

`async with database.begin() as session:` appears there and nowhere else, so
services compose into one atomic operation. **A transaction is never held across
a call to Spotify or Telegram**: a slow API would hold a pool connection for its
whole duration. Do the slow call between two short transactions, the way
`playlists/jobs.py` does.

## 5. Let the database enforce what it can

A constraint holds under concurrency; a `SELECT` followed by an `INSERT` does not.
"One build in flight per user" is a partial unique index, and the service inserts
with `ON CONFLICT DO NOTHING RETURNING` -- no row back is the answer. Status
changes are one `UPDATE ... WHERE status IN (...) RETURNING`: the `WHERE` is the
state machine. Constraint and index names are constants in `models.py`.

## 6. Ids are distinct types

`UserId` and `PlaylistId` are `NewType`s over `UUID`, registered in
`SQLBase.type_annotation_map`; the type checker refuses one where the other
belongs. Models are dataclasses (`MappedAsDataclass`): build rows through them, so
defaults such as the id are applied.

## 7. Errors are messages

`AppError` carries an i18n key and parameters; `app/errors.py` renders it in the
user's language. Anything else is logged with its traceback and the user gets a
generic apology -- never the exception text. Integration errors
(`SpotifyRateLimited`, ...) are mapped to user-facing outcomes by the job or
handler that called the integration.

## 8. Every button is typed and small

Callback data is a `CallbackData` class with typed, constrained fields, so a
hand-crafted button is rejected by the filter before any handler runs.
`tests/unit/test_callbacks.py` holds the largest instance of every class and
fails if one exceeds Telegram's 64 bytes -- or if a class has no example. Buttons
that may be tapped by someone who never started the bot (under inline results)
are deep links into the private chat, not callbacks.

## 9. Every string a user sees is translated and escaped

Text goes through `t(key, language, **params)`; `en.py` and `fa.py` must have the
same keys and placeholders (a test checks). The parse mode is HTML, so a view
`html.escape`s anything it did not write itself -- track and artist names above all.

## 10. Dependencies come from the dispatcher

`database`, `cache`, `spotify`, `jobs` and `channel` are created once in
`run_polling`, stored on the dispatcher, and reach handlers and middlewares as
keyword arguments. Tests put fakes in the same slots via `create_dispatcher`.
Settings are not dependencies: read once at import, from `app.core.config.settings`.

## 11. Infrastructure sits behind a protocol

`CacheBackend`, `RateLimiter` and `SpotifyClient` are protocols; the app never sees
redis or httpx. Each has an in-process fake in `tests/fakes/`, and each real
implementation is tested on its own against the real thing (or a scripted
transport). A cache or limiter failure degrades to "miss" / "allow" -- it never
takes the bot down.

## 12. Slow work is a job

A handler answers within a database round trip. Anything slower (a playlist build
is ten or more Spotify searches) is submitted to the `JobRunner`, with plain values
as arguments (`BuildRequest`), so it could move to a queue without changing.
Jobs are idempotent, and the bot fails builds a restart interrupted.

## 13. Two kinds of tests

- **Unit** (`tests/unit/`): no database. Query builders compiled to SQL, views,
  parsers, the Spotify client against `httpx.MockTransport`.
- **Component** (`tests/component/`): real PostgreSQL (a schema per xdist worker)
  and the real dispatcher; Telegram is a `RecordingSession`, so a test feeds an
  `Update` and asserts on the Bot API calls the bot made.

## 14. Operational work is a CLI command

`python -m cli <command>`, not a shell one-liner. Destructive commands check the
environment first (`reset-db` refuses outside local and test).

## 15. Migrations

Autogenerated from the models and reviewed before committing; revision ids are
timestamps. A model module must be listed in `MODEL_MODULES` or alembic will not
see it. `scripts/check_migrations.py` fails on more than one head.
