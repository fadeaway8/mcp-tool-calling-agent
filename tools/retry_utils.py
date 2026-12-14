"""
Retry and Timeout Utilities (Day 6 Enhanced).

Provides backward-compatible with_retry/with_timeout helpers plus error-type
and read-only-allowlist aware retry policy execution.
"""

from __future__ import annotations

import asyncio
import functools
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")

READ_ONLY_RETRY_ALLOWLIST: set[str] = {
    "file__read_file",
    "file__list_files",
    "sql__run_query",
    "sql__get_schema",
    "calc__calculate",
    "github__get_repo_info",
    "mock__delay_echo",
    "mock__delay_compute",
}

TRANSIENT_EXCEPTION_TYPES = (
    TimeoutError,
    asyncio.TimeoutError,
    ConnectionError,
    OSError,
)


def is_transient_retryable_error(exc: Exception) -> bool:
    """Only transient transport/timeout errors are eligible for automatic retry."""
    return isinstance(exc, TRANSIENT_EXCEPTION_TYPES)


def should_retry_tool(
    tool_name: str,
    is_read_only: bool,
    exc: Exception,
    allowlist: set[str] | None = None,
) -> bool:
    """Determines whether a failed tool call should be retried automatically."""
    if not is_read_only:
        return False
    if allowlist is not None and tool_name not in allowlist:
        return False
    return is_transient_retryable_error(exc)


def with_retry(max_attempts: int = 3, base_delay: float = 1.0):
    """Decorator that retries an async function with exponential backoff."""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    if attempt < max_attempts:
                        delay = base_delay * (2 ** (attempt - 1))
                        await asyncio.sleep(delay)
            raise last_exception  # type: ignore[misc]

        return wrapper

    return decorator


async def with_timeout(coro: Awaitable[T], timeout_seconds: float, operation_name: str = "operation") -> T:
    """Runs a coroutine with a timeout and raises TimeoutError with context."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout_seconds)
    except asyncio.TimeoutError as exc:
        raise TimeoutError(
            f"'{operation_name}' timed out after {timeout_seconds}s"
        ) from exc


async def run_with_tool_retry_policy(
    fn: Callable[[], Awaitable[T]],
    *,
    tool_name: str,
    is_read_only: bool,
    max_attempts: int = 2,
    base_delay: float = 0.25,
    allowlist: set[str] | None = None,
    on_retry: Callable[[int, Exception], None] | None = None,
) -> tuple[T, int]:
    """
    Executes an async tool call according to read-only & transient-error policy.

    Returns (result, attempts_used). Never retries write tools or non-transient errors.
    """
    attempts = 0
    while True:
        attempts += 1
        try:
            result = await fn()
            return result, attempts
        except Exception as exc:
            can_retry = (
                attempts < max_attempts
                and should_retry_tool(
                    tool_name=tool_name,
                    is_read_only=is_read_only,
                    exc=exc,
                    allowlist=allowlist,
                )
            )
            if not can_retry:
                raise
            if on_retry is not None:
                on_retry(attempts, exc)
            delay = base_delay * (2 ** (attempts - 1))
            if delay > 0:
                await asyncio.sleep(delay)
