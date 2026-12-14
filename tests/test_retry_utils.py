"""
Unit tests for retry and timeout utilities.
Phase 10: Verifies retry succeeds after transient failures, and gives up
after max attempts; verifies timeout correctly cancels slow operations.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import asyncio
import pytest
from tools.retry_utils import with_retry, with_timeout


async def test_retry_succeeds_after_transient_failure():
    call_count = {"n": 0}

    @with_retry(max_attempts=3, base_delay=0.01)  # tiny delay for fast tests
    async def flaky_function():
        call_count["n"] += 1
        if call_count["n"] < 2:
            raise ConnectionError("simulated network glitch")
        return "success"

    result = await flaky_function()
    assert result == "success"
    assert call_count["n"] == 2  # failed once, succeeded on 2nd attempt


async def test_retry_gives_up_after_max_attempts():
    @with_retry(max_attempts=3, base_delay=0.01)
    async def always_fails():
        raise ValueError("always broken")

    with pytest.raises(ValueError):
        await always_fails()


async def test_timeout_raises_error_on_slow_operation():
    async def slow_coroutine():
        await asyncio.sleep(2.0)
        return "too slow"

    with pytest.raises(TimeoutError):
        await with_timeout(slow_coroutine(), timeout_seconds=0.1, operation_name="test op")


async def test_timeout_allows_fast_operation():
    async def fast_coroutine():
        await asyncio.sleep(0.01)
        return "fast enough"

    result = await with_timeout(fast_coroutine(), timeout_seconds=1.0, operation_name="test op")
    assert result == "fast enough"