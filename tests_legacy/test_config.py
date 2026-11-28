import importlib.util
import pathlib

import pytest

import config

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPOTIFY_VARS = ('SPOTIFY_CLIENT_ID', 'SPOTIFY_CLIENT_SECRET', 'SPOTIFY_REDIRECT_URI', 'SPOTIFY_REFRESH_TOKEN')


def exec_module(path, name, monkeypatch, **env):
    """Execute a source file as a fresh module, with .env loading disabled and env overridden."""
    monkeypatch.setattr('dotenv.load_dotenv', lambda *args, **kwargs: False)
    for key, value in env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def no_spotify_env():
    return {name: None for name in SPOTIFY_VARS}


def test_config_imports_without_spotify_credentials(monkeypatch):
    fresh = exec_module('config.py', 'config_under_test', monkeypatch, **no_spotify_env())

    assert fresh.SPOTIFY_CLIENT_ID is None
    assert fresh.DATABASE_URL.startswith('mysql+pymysql://')


def test_require_spotify_credentials_names_missing_vars(monkeypatch):
    fresh = exec_module('config.py', 'config_under_test', monkeypatch, **no_spotify_env())

    with pytest.raises(ValueError, match='SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN$'):
        fresh.require_spotify_credentials('SPOTIFY_REFRESH_TOKEN')


def test_require_spotify_credentials_passes_when_set():
    config.require_spotify_credentials()


@pytest.mark.parametrize('module_path', ['bot_service/bot/services/spotify.py', 'spotify_service/spotify/api.py'])
def test_spotify_client_modules_fail_clearly_without_credentials(monkeypatch, module_path):
    monkeypatch.setattr(config, 'SPOTIFY_CLIENT_SECRET', None)

    with pytest.raises(ValueError, match='Missing required Spotify credentials: SPOTIFY_CLIENT_SECRET'):
        exec_module(module_path, 'spotify_client_under_test', monkeypatch)


def test_bot_spotify_module_requires_refresh_token(monkeypatch):
    monkeypatch.setattr(config, 'SPOTIFY_REFRESH_TOKEN', None)

    with pytest.raises(ValueError, match='Missing required Spotify credentials: SPOTIFY_REFRESH_TOKEN'):
        exec_module('bot_service/bot/services/spotify.py', 'spotify_client_under_test', monkeypatch)


def test_missing_db_vars_still_raise_on_import(monkeypatch):
    with pytest.raises(ValueError, match='DB_PASSWORD'):
        exec_module('config.py', 'config_under_test', monkeypatch, DB_PASSWORD=None)


def test_database_url_encodes_credentials_and_defaults_port(monkeypatch):
    fresh = exec_module('config.py', 'config_under_test', monkeypatch,
                        DB_USER='bot user', DB_PASSWORD='p@ss/word:1', DB_PORT=None)

    assert fresh.DATABASE_URL == 'mysql+pymysql://bot%20user:p%40ss%2Fword%3A1@db.invalid:3306/test_db'
