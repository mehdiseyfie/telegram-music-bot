"""One failing test per known bug from REVIEW.md, marked strict xfail.

When a bug gets fixed its test starts passing, strict mode turns that into a
failure, and the marker has to be removed in the same change.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, TimeoutError as PoolTimeoutError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool
from telegram.ext import ApplicationHandlerStop

import database_service.database as database
from bot_service.bot.handlers import start
from bot_service.bot.middlewares import rate_limiter
from database_service.database import crud, models


@pytest.mark.xfail(strict=True, raises=PoolTimeoutError,
                   reason="#3 handlers never close their sessions and get_user's cache key keeps them alive")
async def test_bug3_handlers_do_not_leak_pool_connections(tmp_path, monkeypatch, fake_redis, make_update, make_context):
    engine = create_engine(f"sqlite:///{tmp_path / 'pool.db'}", connect_args={'check_same_thread': False}, poolclass=QueuePool,
                           pool_size=2, max_overflow=0, pool_timeout=0.1)
    models.Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    with session_factory() as seed:
        seed.add_all([models.User(id=f'u-{i}', telegram_id=i) for i in range(1, 4)])
        seed.commit()
    monkeypatch.setattr(database, 'SessionLocal', session_factory)
    monkeypatch.setattr(start, 'force_subscription', AsyncMock(return_value=True))

    # More distinct users than pool slots; each message should give its connection back.
    for telegram_id in range(1, 4):
        await start.handle_message(make_update(text='hello', user_id=telegram_id), make_context())


@pytest.mark.xfail(strict=True, raises=RuntimeError,
                   reason="#4 cachetools @cached on an async def caches the coroutine; the second call re-awaits it")
async def test_bug4_get_cached_user_can_be_called_twice(monkeypatch):
    user = MagicMock(language='en')
    monkeypatch.setattr(start, 'get_db', lambda: iter([object()]))
    monkeypatch.setattr(start, 'get_user', MagicMock(return_value=user))
    start.user_cache.clear()
    try:
        assert await start.get_cached_user(1) is user
        assert await start.get_cached_user(1) is user
    finally:
        start.user_cache.clear()


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="#5 get_user returns a detached User rebuilt from Redis, so the language change is never saved")
def test_bug5_language_change_is_persisted(db, fake_redis):
    crud.create_user(db, 42, 'alice')  # also caches user:42 in Redis

    crud.update_user_language(db, 42, 'fa')

    db.expire_all()
    assert db.query(models.User).filter_by(telegram_id=42).one().language == 'fa'


@pytest.mark.xfail(strict=True,
                   reason="#6 returning False does not stop later handlers; the middleware must raise ApplicationHandlerStop")
async def test_bug6_rate_limited_update_stops_handler_chain(make_update, make_context):
    middleware = rate_limiter.AdvancedRateLimitMiddleware(limit=1, window=60, cooldown_time=120)
    middleware.limiter = MagicMock()
    middleware.limiter.is_allowed.return_value = False
    middleware.limiter.get_cooldown_time.return_value = 10

    with pytest.raises(ApplicationHandlerStop):
        await middleware.middleware(make_update(text='hi'), make_context())


@pytest.mark.xfail(strict=True, raises=IntegrityError,
                   reason="#15 start_command caches None in user_data, so a second /start creates the user again")
async def test_bug15_second_start_does_not_recreate_user(monkeypatch, db, fake_redis, make_update, make_context):
    monkeypatch.setattr(start, 'force_subscription', AsyncMock(return_value=True))
    monkeypatch.setattr(start, 'get_cached_user', AsyncMock(return_value=None))
    monkeypatch.setattr(start, 'get_db', lambda: iter([db]))
    monkeypatch.setattr(start, 'show_main_menu', AsyncMock())
    context = make_context()

    await start.start_command(make_update(text='/start', user_id=42), context)
    await start.start_command(make_update(text='/start', user_id=42), context)

    assert db.query(models.User).filter_by(telegram_id=42).count() == 1
