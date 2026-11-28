from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from telegram.ext import Application, MessageHandler

from bot_service.bot.middlewares import rate_limiter


class FakePipeline:
    """Queues sorted-set commands and runs them against FakeZSetRedis on execute()."""

    def __init__(self, redis):
        self.redis = redis
        self.ops = []

    def __getattr__(self, name):
        command = getattr(self.redis, name)
        return lambda *args, **kwargs: self.ops.append(lambda: command(*args, **kwargs))

    def execute(self):
        return [op() for op in self.ops]


class FakeZSetRedis:
    def __init__(self):
        self.zsets = {}

    def pipeline(self, transaction=True):
        return FakePipeline(self)

    def zremrangebyscore(self, key, low, high):
        zset = self.zsets.get(key, {})
        stale = [member for member, score in zset.items() if low <= score <= high]
        for member in stale:
            del zset[member]
        return len(stale)

    def zcard(self, key):
        return len(self.zsets.get(key, {}))

    def zadd(self, key, mapping):
        zset = self.zsets.setdefault(key, {})
        added = sum(str(member) not in zset for member in mapping)
        zset.update({str(member): float(score) for member, score in mapping.items()})
        return added

    def expire(self, key, seconds):
        return True

    def zrange(self, key, start, end, withscores=False):
        items = sorted(self.zsets.get(key, {}).items(), key=lambda item: item[1])[start:end + 1]
        return items if withscores else [member for member, _ in items]


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(value=1_700_000_000)
    monkeypatch.setattr(rate_limiter, 'time', SimpleNamespace(time=lambda: now.value))
    return now


@pytest.fixture
def redis(monkeypatch):
    fake = FakeZSetRedis()
    monkeypatch.setattr(rate_limiter, 'redis_client', fake)
    return fake


def calls(limiter, user_id, clock, count):
    """Make `count` requests one second apart (avoids the same-second merge in #6)."""
    results = []
    for _ in range(count):
        results.append(limiter.is_allowed(user_id))
        clock.value += 1
    return results


def test_limiter_blocks_once_over_the_limit(redis, clock):
    limiter = rate_limiter.AdvancedRateLimiter(max_calls=2, time_frame=60, cooldown_time=120)

    results = calls(limiter, 1, clock, 5)

    assert results[:2] == [True, True]
    assert results[-1] is False


def test_limiter_allows_again_after_window(redis, clock):
    limiter = rate_limiter.AdvancedRateLimiter(max_calls=2, time_frame=60, cooldown_time=120)
    calls(limiter, 1, clock, 5)

    clock.value += 61

    assert limiter.is_allowed(1) is True


def test_limiter_tracks_users_separately(redis, clock):
    limiter = rate_limiter.AdvancedRateLimiter(max_calls=2, time_frame=60, cooldown_time=120)
    calls(limiter, 1, clock, 5)

    assert calls(limiter, 2, clock, 2) == [True, True]


def test_cooldown_counts_from_oldest_call(redis, clock):
    limiter = rate_limiter.AdvancedRateLimiter(max_calls=2, time_frame=60, cooldown_time=120)
    assert limiter.get_cooldown_time(1) == 0

    limiter.is_allowed(1)
    clock.value += 30

    assert limiter.get_cooldown_time(1) == 90


def middleware_with(allowed, cooldown=42):
    middleware = rate_limiter.AdvancedRateLimitMiddleware(limit=2, window=60, cooldown_time=120)
    middleware.limiter = MagicMock()
    middleware.limiter.is_allowed.return_value = allowed
    middleware.limiter.get_cooldown_time.return_value = cooldown
    return middleware


async def test_middleware_lets_allowed_updates_through(make_update, make_context):
    update = make_update(text='hi')

    assert await middleware_with(allowed=True).middleware(update, make_context()) is True
    update.message.reply_text.assert_not_awaited()


async def test_middleware_warns_blocked_message(make_update, make_context):
    update = make_update(text='hi')

    assert await middleware_with(allowed=False).middleware(update, make_context()) is False
    update.message.reply_text.assert_awaited_once()
    assert 'wait 42 seconds' in update.message.reply_text.await_args.args[0]


async def test_middleware_alerts_blocked_callback(make_update, make_context):
    update = make_update(callback_data='menu')

    assert await middleware_with(allowed=False).middleware(update, make_context()) is False
    update.callback_query.answer.assert_awaited_once()
    assert update.callback_query.answer.await_args.kwargs == {'show_alert': True}


def test_setup_registers_handler_in_group_minus_one():
    application = Application.builder().token('123456:TEST-TOKEN').build()

    rate_limiter.setup_rate_limiter(application, limit=5, window=60, cooldown_time=120)

    [handler] = application.handlers[-1]
    assert isinstance(handler, MessageHandler)
