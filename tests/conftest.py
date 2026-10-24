import os
import socket
from unittest.mock import AsyncMock, MagicMock

import pytest

# Dummy settings so config, the DB package and the Spotify clients import without
# a .env file. Nothing below connects anywhere; _no_network enforces that.
os.environ.update({
    'TELEGRAM_BOT_TOKEN': '123456:TEST-TOKEN',
    'SPOTIFY_CLIENT_ID': 'test-client-id',
    'SPOTIFY_CLIENT_SECRET': 'test-client-secret',
    'SPOTIFY_REDIRECT_URI': 'http://localhost/callback',
    'SPOTIFY_USERNAME': 'test-spotify-user',
    'DB_HOST': 'db.invalid',
    'DB_PORT': '3306',
    'DB_NAME': 'test_db',
    'DB_USER': 'test_user',
    'DB_PASSWORD': 'test_password',
    'REDIS_HOST': 'redis.invalid',
    'LOGSTASH_ENABLED': 'false',
})

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database_service.database as database
from database_service.database import crud, models

_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Fail fast if a test tries to reach Telegram, Spotify, Redis or MySQL."""
    def guard(real):
        def connect(self, address, *args, **kwargs):
            if self.family in (socket.AF_INET, socket.AF_INET6):
                raise RuntimeError(f"Tests must not open network connections (tried {address!r})")
            return real(self, address, *args, **kwargs)
        return connect

    monkeypatch.setattr(socket.socket, 'connect', guard(_real_connect))
    monkeypatch.setattr(socket.socket, 'connect_ex', guard(_real_connect_ex))


class FakeRedis:
    """Dict-backed stand-in for the sync redis client used by crud.py."""

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value
        return True

    def delete(self, *keys):
        return sum(self.store.pop(key, None) is not None for key in keys)


@pytest.fixture
def fake_redis(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(crud, 'redis_client', redis)
    return redis


@pytest.fixture(autouse=True)
def _clear_crud_caches():
    crud.user_cache.clear()
    crud.language_cache.clear()
    yield
    crud.user_cache.clear()
    crud.language_cache.clear()


@pytest.fixture
def db_engine():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    models.Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(db_engine):
    session = sessionmaker(bind=db_engine, autocommit=False, autoflush=False)()
    yield session
    session.close()


@pytest.fixture
def session_local(monkeypatch, db_engine):
    """Point the handlers' database.SessionLocal at the in-memory test database."""
    factory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False)
    monkeypatch.setattr(database, 'SessionLocal', factory)
    return factory


@pytest.fixture
def make_context():
    def factory(user_data=None, member_status='member'):
        context = MagicMock()
        context.user_data = {} if user_data is None else user_data
        context.bot.get_chat_member = AsyncMock(return_value=MagicMock(status=member_status))
        context.bot.send_message = AsyncMock()
        return context
    return factory


@pytest.fixture
def make_update():
    """Build a mock Update carrying a text message, a callback query or an inline query."""
    def factory(*, text=None, callback_data=None, inline_query=None, user_id=1, username='alice'):
        update = MagicMock()
        update.effective_user.id = user_id
        update.effective_user.username = username
        update.message = None
        update.callback_query = None
        update.inline_query = None
        if callback_data is not None:
            update.callback_query = MagicMock(data=callback_data)
            update.callback_query.from_user.id = user_id
            update.callback_query.answer = AsyncMock()
            update.callback_query.edit_message_text = AsyncMock()
        elif inline_query is not None:
            update.inline_query = MagicMock(query=inline_query)
            update.inline_query.answer = AsyncMock()
        else:
            update.message = MagicMock(text=text or '')
            update.message.reply_text = AsyncMock()
        return update
    return factory


def keyboard_callback_data(reply_markup):
    """Flatten an InlineKeyboardMarkup into its callback_data values (None for URL/inline buttons)."""
    return [button.callback_data for row in reply_markup.inline_keyboard for button in row]


@pytest.fixture
def callback_data_of():
    return keyboard_callback_data
