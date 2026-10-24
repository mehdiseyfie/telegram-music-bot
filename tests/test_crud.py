import json

import pytest
from sqlalchemy.exc import IntegrityError

from database_service.database import crud, models


def test_create_user_persists_and_caches_in_redis(db, fake_redis):
    user = crud.create_user(db, 42, 'alice')

    stored = db.query(models.User).filter_by(telegram_id=42).one()
    assert stored.id == user.id
    assert stored.username == 'alice'
    assert stored.language == 'en'
    cached = json.loads(fake_redis.store['user:42'])
    assert cached['telegram_id'] == 42
    assert cached['username'] == 'alice'


def test_create_user_twice_raises_and_rolls_back(db, fake_redis):
    crud.create_user(db, 42, 'alice')

    with pytest.raises(IntegrityError):
        crud.create_user(db, 42, 'alice')

    assert db.query(models.User).count() == 1


def test_get_user_reads_database_on_redis_miss_and_caches(db, fake_redis):
    db.add(models.User(id='u-1', telegram_id=7, username='bob'))
    db.commit()

    user = crud.get_user(db, 7)

    assert user.id == 'u-1'
    assert json.loads(fake_redis.store['user:7'])['username'] == 'bob'


def test_get_user_unknown_returns_none_without_caching(db, fake_redis):
    assert crud.get_user(db, 999) is None
    assert 'user:999' not in fake_redis.store


def test_get_user_builds_user_from_redis_on_hit(db, fake_redis):
    fake_redis.store['user:5'] = json.dumps(
        {'id': 'u-5', 'telegram_id': 5, 'username': 'carol', 'language': 'fa', 'created_at': None})

    user = crud.get_user(db, 5)

    assert (user.id, user.telegram_id, user.language) == ('u-5', 5, 'fa')
    assert db.query(models.User).count() == 0


def test_update_user_language_when_user_not_in_redis(db, fake_redis):
    db.add(models.User(id='u-1', telegram_id=7, username='bob'))
    db.commit()

    crud.update_user_language(db, 7, 'fa')

    db.expire_all()
    assert db.query(models.User).filter_by(telegram_id=7).one().language == 'fa'


def test_playlist_and_tracks_round_trip(db, fake_redis):
    user = crud.create_user(db, 42, 'alice')
    crud.create_playlist_for_database(db, user.id, 'pl-1', 'Happy Mix', 'desc', created_by='alice', mood='happy')
    crud.create_playlist_tracks_bulk(db, [
        {'playlist_id': 'pl-1', 'spotify_track_id': 't1', 'name': 'One', 'artist': 'A', 'album': 'X', 'duration_ms': 1000},
        {'playlist_id': 'pl-1', 'spotify_track_id': 't2', 'name': 'Two', 'artist': 'B', 'album': 'Y', 'duration_ms': 2000},
    ])
    crud.update_playlist_track_count(db, 'pl-1', 2)

    playlists = crud.get_user_playlists(db, user.id)
    assert [(p.name, p.mood, p.track_count) for p in playlists] == [('Happy Mix', 'happy', 2)]
    assert sorted(t.spotify_track_id for t in crud.get_playlist_tracks(db, 'pl-1')) == ['t1', 't2']
