"""
Rate Limiter - Prevents a single API key from overwhelming the agent
with too many requests in a short time window.
Phase 9: Simple sliding-window rate limiter (in-memory).
"""

import time
from collections import defaultdict, deque


class RateLimiter:
    """
    Allows at most `max_requests` per `window_seconds` for each API key.
    Uses an in-memory sliding window - fine for a single-process agent.
    (A distributed agent, Phase 12+, would use Redis for this instead.)
    """

    def __init__(self, max_requests: int = 10, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.request_log = defaultdict(deque)

    def check_and_record(self, api_key: str) -> bool:
        """
        Returns True if the request is allowed, False if the rate limit
        has been exceeded. Records the request timestamp if allowed.
        """
        now = time.monotonic()
        timestamps = self.request_log[api_key]

        while timestamps and now - timestamps[0] > self.window_seconds:
            timestamps.popleft()

        if len(timestamps) >= self.max_requests:
            return False

        timestamps.append(now)
        return True


rate_limiter = RateLimiter(max_requests=10, window_seconds=60.0)