"""Unit tests for AsyncRedisRateLimiter atomicity & failure policies (Day 6)."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from redis.exceptions import ConnectionError as RedisConnectionError

from auth.redis_rate_limiter import AsyncRedisRateLimiter


class FakeAtomicRedisClient:
    """In-memory async Redis stub executing sliding-window Lua atomically."""

    def __init__(self):
        self.zsets: dict[str, dict[str, float]] = {}
        self.eval_calls = 0

    async def eval(self, script, numkeys, key, window_start, now, max_requests, ttl_seconds, member):
        self.eval_calls += 1
        ws = float(window_start)
        ts = float(now)
        limit = int(max_requests)
        bucket = self.zsets.setdefault(key, {})
        expired = [m for m, score in bucket.items() if score <= ws]
        for m in expired:
            del bucket[m]
        if len(bucket) >= limit:
            return [0, len(bucket)]
        bucket[member] = ts
        return [1, len(bucket)]


class FailingRedisClient:
    async def eval(self, *args, **kwargs):
        raise RedisConnectionError("Redis connection refused")


async def test_concurrent_same_key_respects_atomic_quota(monkeypatch):
    monkeypatch.setattr("auth.redis_rate_limiter.time.time", lambda: 1700000000.0)
    fake_client = FakeAtomicRedisClient()
    limiter = AsyncRedisRateLimiter(max_requests=5, window_seconds=60.0, client=fake_client)

    decisions = await asyncio.gather(*(limiter.check("same-key") for _ in range(12)))
    allowed_count = sum(1 for d in decisions if d.allowed)
    blocked_count = sum(1 for d in decisions if not d.allowed)

    assert allowed_count == 5
    assert blocked_count == 7
    assert fake_client.eval_calls == 12
    assert len(fake_client.zsets["rate_limit:same-key"]) == 5


async def test_disconnect_policy_open_vs_closed():
    open_limiter = AsyncRedisRateLimiter(
        max_requests=5,
        window_seconds=60.0,
        fail_policy="open",
        client=FailingRedisClient(),
    )
    dec_open = await open_limiter.check("k1")
    assert dec_open.allowed is True
    assert dec_open.policy_applied == "fail_open"
    assert dec_open.redis_error is not None

    closed_limiter = AsyncRedisRateLimiter(
        max_requests=5,
        window_seconds=60.0,
        fail_policy="closed",
        client=FailingRedisClient(),
    )
    dec_closed = await closed_limiter.check("k1")
    assert dec_closed.allowed is False
    assert dec_closed.policy_applied == "fail_closed"
    assert dec_closed.redis_error is not None


async def test_timeout_triggers_fail_policy(monkeypatch):
    class HangingRedisClient:
        async def eval(self, *args, **kwargs):
            await asyncio.sleep(2.0)
            return [1, 1]

    orig_wait_for = asyncio.wait_for

    async def fast_wait_for(coro, timeout):
        return await orig_wait_for(coro, timeout=0.05)

    monkeypatch.setattr("auth.redis_rate_limiter.asyncio.wait_for", fast_wait_for)
    limiter = AsyncRedisRateLimiter(
        max_requests=5,
        window_seconds=60.0,
        fail_policy="open",
        client=HangingRedisClient(),
    )
    dec = await limiter.check("k_timeout")
    assert dec.allowed is True
    assert dec.policy_applied == "fail_open"
    assert dec.redis_error is not None
