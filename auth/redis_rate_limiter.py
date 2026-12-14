"""
Async Atomic Redis-Backed Rate Limiter (Day 6).

Uses redis.asyncio and an atomic Lua sliding-window script so concurrent
requests with the same API key never bypass the configured quota, and uses
unique member IDs per request timestamp. Explicitly logs & records fail-open
or fail-closed behavior when Redis is unavailable.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from dataclasses import dataclass
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from observability.logger import logger
from observability.metrics import RATE_LIMIT_COUNTER

SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local window_start = tonumber(ARGV[1])
local now = tonumber(ARGV[2])
local max_requests = tonumber(ARGV[3])
local ttl_seconds = tonumber(ARGV[4])
local member = ARGV[5]

redis.call('ZREMRANGEBYSCORE', key, 0, window_start)
local current = redis.call('ZCARD', key)
if current >= max_requests then
    return {0, current}
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, ttl_seconds)
return {1, current + 1}
"""


@dataclass
class RateLimitDecision:
    allowed: bool
    current_count: int
    limit: int
    policy_applied: str
    redis_error: str | None = None


class AsyncRedisRateLimiter:
    """Async sliding-window rate limiter backed by atomic Redis Lua execution."""

    def __init__(
        self,
        max_requests: int | None = None,
        window_seconds: float | None = None,
        redis_host: str | None = None,
        redis_port: int | None = None,
        fail_policy: str | None = None,
        client: Any | None = None,
    ):
        self.max_requests = int(
            max_requests if max_requests is not None else os.getenv("RATE_LIMIT_MAX_REQUESTS", "30")
        )
        self.window_seconds = float(
            window_seconds if window_seconds is not None else os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")
        )
        policy = (fail_policy or os.getenv("RATE_LIMIT_FAIL_POLICY") or "open").strip().lower()
        if policy not in {"open", "closed"}:
            raise ValueError(f"Unsupported RATE_LIMIT_FAIL_POLICY: {policy}")
        self.fail_policy = policy

        self.redis_host = redis_host or os.getenv("REDIS_HOST", "localhost")
        self.redis_port = int(redis_port if redis_port is not None else os.getenv("REDIS_PORT", "6379"))

        self._external_client = client
        self._client: Any | None = client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = aioredis.Redis(
                host=self.redis_host,
                port=self.redis_port,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None and self._external_client is None:
            await self._client.aclose()
            self._client = None

    async def check(self, api_key: str) -> RateLimitDecision:
        """Atomically checks and records a request in the sliding window."""
        redis_key = f"rate_limit:{api_key}"
        now = time.time()
        window_start = now - self.window_seconds
        ttl_seconds = max(1, int(self.window_seconds) + 5)
        member = f"{now:.6f}:{uuid.uuid4().hex[:8]}"

        client = self._get_client()
        try:
            raw = await asyncio.wait_for(
                client.eval(
                    SLIDING_WINDOW_LUA,
                    1,
                    redis_key,
                    str(window_start),
                    str(now),
                    str(self.max_requests),
                    str(ttl_seconds),
                    member,
                ),
                timeout=1.0,
            )
            allowed_flag = int(raw[0]) == 1
            current_count = int(raw[1])
            outcome = "allowed" if allowed_flag else "blocked"
            RATE_LIMIT_COUNTER.labels(outcome=outcome).inc()
            return RateLimitDecision(
                allowed=allowed_flag,
                current_count=current_count,
                limit=self.max_requests,
                policy_applied="enforced",
            )
        except (RedisError, OSError, TimeoutError, asyncio.TimeoutError) as exc:
            RATE_LIMIT_COUNTER.labels(outcome="redis_error").inc()
            allow_on_failure = self.fail_policy == "open"
            logger.warning(
                "redis_rate_limiter_unavailable",
                extra={
                    "fail_policy": self.fail_policy,
                    "allowed": allow_on_failure,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            return RateLimitDecision(
                allowed=allow_on_failure,
                current_count=0,
                limit=self.max_requests,
                policy_applied=f"fail_{self.fail_policy}",
                redis_error=f"{type(exc).__name__}: {exc}",
            )

    async def check_and_record(self, api_key: str) -> bool:
        decision = await self.check(api_key)
        return decision.allowed


redis_rate_limiter = AsyncRedisRateLimiter()
