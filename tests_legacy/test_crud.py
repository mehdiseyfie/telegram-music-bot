import pytest
from sqlalchemy.exc import IntegrityError

from database_service.database import crud, models


def test_create_user_persists(db):
    user = crud.create_user(db, 42, 'alice')

    stored = db.query(models.User).filter_by(telegram_id=42).one()
    assert stored.id == user.id
    assert stored.username == 'alice'
    assert stored.language == 'en'


def test_create_user_twice_raises_and_rolls_back(db):
    crud.create_user(db, 42, 'alice')

    with pytest.raises(IntegrityError):
        crud.create_user(db, 42, 'alice')

    assert db.query(models.User).count() == 1


def test_create_user_with_language(db):
    assert crud.create_user(db, 42, 'alice', language='fa').language == 'fa'


@pytest.mark.parametrize('language_code, expected', [('fa', 'fa'), ('fa-IR', 'fa'), ('en', 'en'), (None, 'en')])
def test_get_or_create_user_sets_new_users_language_from_telegram(db, language_code, expected):
    assert crud.get_or_create_user(db, 42, 'alice', language_code).language == expected


def test_get_or_create_user_creates_once(db):
    first = crud.get_or_create_user(db, 42, 'alice', 'fa')
    second = crud.get_or_create_user(db, 42, 'alice', 'fa')

    assert first.id == second.id
    assert db.query(models.User).count() == 1


def test_get_or_create_user_keeps_existing_users_language(db):
    db.add(models.User(id='u-1', telegram_id=42, language='fa'))
    db.commit()

    assert crud.get_or_create_user(db, 42, 'alice', 'en').language == 'fa'


def test_get_or_create_user_recovers_from_concurrent_insert(db, monkeypatch):
    db.add(models.User(id='u-1', telegram_id=42, username='alice'))
    db.commit()
    real_get_user = crud.get_user
    lookups = []

    def racy_get_user(session, telegram_id):
        # The first lookup misses: the other request hadn't committed yet
        lookups.append(telegram_id)
        return None if len(lookups) == 1 else real_get_user(session, telegram_id)

    monkeypatch.setattr(crud, 'get_user', racy_get_user)

    user = crud.get_or_create_user(db, 42, 'alice')

    assert len(lookups) == 2
    assert user.id == 'u-1'
    assert db.query(models.User).count() == 1


def test_get_user_reads_database(db):
    db.add(models.User(id='u-1', telegram_id=7, username='bob'))
    db.commit()

    user = crud.get_user(db, 7)

    assert (user.id, user.username) == ('u-1', 'bob')
    assert user in db  # a session-bound row, so updates to it are saved


def test_get_user_unknown_returns_none(db):
    assert crud.get_user(db, 999) is None


def test_update_user_language_unknown_user_returns_none(db):
    assert crud.update_user_language(db, 999, 'fa') is None


def test_playlist_and_tracks_round_trip(db):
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
