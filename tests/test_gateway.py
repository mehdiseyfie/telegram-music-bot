from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from api_gateway.gateway import main as gateway


class FakeAsyncClient:
    """Replaces httpx.AsyncClient inside the gateway; records requests and returns canned JSON."""

    requests = []
    payload = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, headers=None):
        return self._respond('GET', url, None)

    async def post(self, url, headers=None, json=None):
        return self._respond('POST', url, json)

    def _respond(self, method, url, body):
        self.requests.append((method, url, body))
        return httpx.Response(200, json=self.payload, request=httpx.Request(method, url))


@pytest.fixture
def client(monkeypatch):
    FakeAsyncClient.requests = []
    FakeAsyncClient.payload = {}
    monkeypatch.setattr(gateway.httpx, 'AsyncClient', FakeAsyncClient)
    monkeypatch.setattr(gateway, 'circuit_breakers', {'spotify': gateway.CircuitBreaker(), 'database': gateway.CircuitBreaker()})
    return TestClient(gateway.app)


def test_health(client):
    assert client.get('/health').json() == {'status': 'healthy'}


def test_search_track_forwards_to_spotify_service(client):
    FakeAsyncClient.payload = {'tracks': []}

    response = client.post('/search_track', json={'query': 'test'})

    assert response.status_code == 200
    assert response.json() == {'tracks': []}
    assert FakeAsyncClient.requests == [('POST', 'http://spotify_service:8000/search_track', {'query': 'test'})]


def test_create_playlist_forwards_to_database_service(client):
    FakeAsyncClient.payload = {'id': 'playlist_id'}
    body = {'name': 'Mix', 'tracks': ['t1', 't2'], 'user_id': 123}

    response = client.post('/create_playlist', json=body)

    assert response.json() == {'id': 'playlist_id'}
    assert FakeAsyncClient.requests == [
        ('POST', 'http://database_service:8000/create_playlist', {**body, 'description': None})]


def test_get_user_forwards_get(client):
    FakeAsyncClient.payload = {'telegram_id': 5}

    assert client.get('/get_user/5').json() == {'telegram_id': 5}
    assert FakeAsyncClient.requests == [('GET', 'http://database_service:8000/get_user/5', None)]


def test_invalid_body_is_rejected_without_upstream_call(client):
    assert client.post('/search_track', json={}).status_code == 422
    assert FakeAsyncClient.requests == []


def test_service_health_reports_breakers(client):
    for _ in range(gateway.CIRCUIT_BREAKER_THRESHOLD):
        gateway.circuit_breakers['spotify'].record_failure()

    body = client.get('/service_health').json()

    assert body['spotify_service'] == {'status': 'open', 'failures': gateway.CIRCUIT_BREAKER_THRESHOLD}
    assert body['database_service'] == {'status': 'closed', 'failures': 0}


def test_circuit_breaker_opens_and_recovers(monkeypatch):
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(gateway, 'time', SimpleNamespace(time=lambda: clock.now))
    breaker = gateway.CircuitBreaker(threshold=2, timeout=60)

    breaker.record_failure()
    assert breaker.can_execute()
    breaker.record_failure()
    assert not breaker.can_execute()

    clock.now += 60
    assert breaker.can_execute()
    assert breaker.failures == 0
