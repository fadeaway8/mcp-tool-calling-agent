"""
Unit tests for the RateLimiter class.
Phase 10: Verifies sliding-window rate limiting behavior in isolation.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from auth.rate_limiter import RateLimiter


def test_allows_requests_under_limit():
    """A key making fewer requests than the limit should always be allowed."""
    limiter = RateLimiter(max_requests=5, window_seconds=60.0)

    for _ in range(5):
        assert limiter.check_and_record("test-key-1") is True


def test_blocks_requests_over_limit():
    """The 6th request within the window should be blocked when limit is 5."""
    limiter = RateLimiter(max_requests=5, window_seconds=60.0)

    for _ in range(5):
        limiter.check_and_record("test-key-2")

    # 6th request should be denied
    assert limiter.check_and_record("test-key-2") is False


def test_different_keys_have_independent_limits():
    """One API key hitting its limit should not affect a different key."""
    limiter = RateLimiter(max_requests=2, window_seconds=60.0)

    limiter.check_and_record("key-A")
    limiter.check_and_record("key-A")
    assert limiter.check_and_record("key-A") is False  # key-A is now over limit

    # key-B should still be allowed - independent counter
    assert limiter.check_and_record("key-B") is True


def test_sliding_window_allows_requests_after_expiry():
    """Requests older than the window should no longer count against the limit."""
    limiter = RateLimiter(max_requests=1, window_seconds=0.1)  # very short window for testing

    assert limiter.check_and_record("key-C") is True
    assert limiter.check_and_record("key-C") is False  # immediately over limit

    import time
    time.sleep(0.15)  # wait for the window to expire

    assert limiter.check_and_record("key-C") is True  # window expired, allowed again