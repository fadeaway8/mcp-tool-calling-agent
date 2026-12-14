"""
Bounded Tool Executor (Day 6).

Centralizes pre-execution checks (existence, candidate membership, role
authorization, JSON Schema validation), bounded asyncio concurrency, timeout
handling, read-only retry policy, error classification, and metrics.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from agent.tool_registry import ToolRegistry, ToolValidationError, UnknownToolError
from auth.auth_manager import AuthManager, AuthorizationError
from observability.logger import logger
from observability.metrics import (
    AUTH_FAILURE_COUNTER,
    TOOL_CALL_COUNTER,
    TOOL_CALL_DURATION,
    TOOL_DENIED_COUNTER,
    TOOL_RETRY_COUNTER,
    TOOL_TIMEOUT_COUNTER,
)
from tools.retry_utils import run_with_tool_retry_policy, with_timeout


@dataclass
class ToolExecutionRequest:
    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    parse_error: str | None = None


@dataclass
class ToolExecutionResult:
    tool_call_id: str
    tool_name: str
    server_name: str | None
    ok: bool
    output: str
    error_category: str | None = None
    duration_ms: float = 0.0
    attempts: int = 1
    retries: int = 0

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "tool_call_id": self.tool_call_id,
            "tool_name": self.tool_name,
            "server_name": self.server_name,
            "ok": self.ok,
            "error_category": self.error_category,
            "duration_ms": round(self.duration_ms, 2),
            "attempts": self.attempts,
            "retries": self.retries,
            "output_preview": self.output[:240],
        }


@dataclass
class BatchExecutionSummary:
    results: list[ToolExecutionResult]
    max_in_flight: int = 0
    wall_duration_ms: float = 0.0
    any_out_of_candidate: bool = False
    denied_tools: list[str] = field(default_factory=list)


def _extract_mcp_result_text(tool_result: Any) -> tuple[str, bool]:
    if isinstance(tool_result, str):
        is_err = tool_result.strip().lower().startswith("error:")
        return tool_result, is_err

    parts: list[str] = []
    for block in getattr(tool_result, "content", []) or []:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    text = "".join(parts)
    is_error_flag = bool(getattr(tool_result, "isError", False))
    is_business_error = is_error_flag or text.strip().lower().startswith("error:")
    return text, is_business_error


class ToolExecutor:
    """Executes tool calls with bounded concurrency, validation, auth, timeout, and retry."""

    def __init__(
        self,
        registry: ToolRegistry,
        auth_manager: AuthManager,
        sessions: dict[str, Any] | None = None,
        *,
        max_concurrency: int = 4,
        timeout_seconds: float = 15.0,
        max_attempts: int = 2,
        retry_base_delay: float = 0.2,
        retry_allowlist: set[str] | None = None,
        call_fn: Callable[[Any, str, dict[str, Any]], Awaitable[Any]] | None = None,
    ):
        self.registry = registry
        self.auth_manager = auth_manager
        self.sessions = sessions or {}
        self.max_concurrency = max(1, int(max_concurrency))
        self.timeout_seconds = float(timeout_seconds)
        self.max_attempts = max(1, int(max_attempts))
        self.retry_base_delay = float(retry_base_delay)
        self.retry_allowlist = retry_allowlist
        self._call_fn = call_fn

    async def _invoke_mcp(self, session: Any, local_name: str, arguments: dict[str, Any]) -> Any:
        if self._call_fn is not None:
            return await self._call_fn(session, local_name, arguments)
        return await session.call_tool(local_name, arguments=arguments)

    async def execute_one(
        self,
        req: ToolExecutionRequest,
        *,
        role: str,
        candidate_tools: set[str] | None = None,
    ) -> ToolExecutionResult:
        start = time.monotonic()

        if req.parse_error:
            TOOL_DENIED_COUNTER.labels(tool_name=req.tool_name or "unknown", reason="json_parse_error").inc()
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=req.tool_name,
                server_name=None,
                ok=False,
                output=f"Error: Invalid JSON tool arguments for '{req.tool_name}' - {req.parse_error}",
                error_category="validation_error",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        if not self.registry.has_tool(req.tool_name):
            TOOL_DENIED_COUNTER.labels(tool_name=req.tool_name or "unknown", reason="unknown_tool").inc()
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=req.tool_name,
                server_name=None,
                ok=False,
                output=f"Error: Unknown tool '{req.tool_name}'. Use only tools from the provided tool list.",
                error_category="unknown_tool",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        spec = self.registry.get(req.tool_name)

        # Authorization check BEFORE candidate membership check so forbidden tools are always flagged as auth_denied
        try:
            self.auth_manager.authorize(role, spec.unified_name)
        except AuthorizationError as exc:
            AUTH_FAILURE_COUNTER.labels(failure_type="authorization").inc()
            TOOL_DENIED_COUNTER.labels(tool_name=spec.unified_name, reason="auth_denied").inc()
            logger.warning(
                "authorization_denied",
                extra={"role": role, "tool_name": spec.unified_name},
            )
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=f"Error: Access denied - {exc}",
                error_category="auth_denied",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        if candidate_tools is not None and spec.unified_name not in candidate_tools:
            TOOL_DENIED_COUNTER.labels(tool_name=spec.unified_name, reason="out_of_candidate").inc()
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=(
                    f"Error: Tool '{spec.unified_name}' is not in the current round candidate set. "
                    "Select from the injected tools or request tool expansion."
                ),
                error_category="out_of_candidate",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        try:
            self.registry.validate_arguments(spec.unified_name, req.arguments)
        except (ToolValidationError, UnknownToolError) as exc:
            TOOL_DENIED_COUNTER.labels(tool_name=spec.unified_name, reason="validation_error").inc()
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=f"Error: Parameter validation failed - {exc}",
                error_category="validation_error",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        session = self.sessions.get(spec.server_name)
        if session is None and self._call_fn is None:
            TOOL_CALL_COUNTER.labels(tool_name=spec.unified_name, outcome="mcp_error").inc()
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=f"Error: MCP session unavailable for server '{spec.server_name}'",
                error_category="mcp_error",
                duration_ms=(time.monotonic() - start) * 1000.0,
                attempts=0,
            )

        retries_recorded = 0

        def _on_retry(attempt_num: int, exc: Exception) -> None:
            nonlocal retries_recorded
            retries_recorded += 1
            TOOL_RETRY_COUNTER.labels(
                tool_name=spec.unified_name,
                reason=type(exc).__name__,
            ).inc()
            logger.warning(
                "tool_call_retry",
                extra={
                    "tool_name": spec.unified_name,
                    "attempt": attempt_num,
                    "error": str(exc),
                },
            )

        async def _single_attempt():
            return await with_timeout(
                self._invoke_mcp(session, spec.local_name, req.arguments),
                self.timeout_seconds,
                f"tool call '{spec.unified_name}' on {spec.server_name}",
            )

        try:
            raw_result, attempts = await run_with_tool_retry_policy(
                _single_attempt,
                tool_name=spec.unified_name,
                is_read_only=spec.read_only,
                max_attempts=self.max_attempts,
                base_delay=self.retry_base_delay,
                allowlist=self.retry_allowlist,
                on_retry=_on_retry,
            )
            duration_s = time.monotonic() - start
            TOOL_CALL_DURATION.labels(tool_name=spec.unified_name).observe(duration_s)

            text, is_business_err = _extract_mcp_result_text(raw_result)
            if is_business_err:
                TOOL_CALL_COUNTER.labels(tool_name=spec.unified_name, outcome="business_error").inc()
                logger.info(
                    "tool_call_business_error",
                    extra={
                        "tool_name": spec.unified_name,
                        "server_name": spec.server_name,
                        "duration_seconds": round(duration_s, 3),
                    },
                )
                return ToolExecutionResult(
                    tool_call_id=req.tool_call_id,
                    tool_name=spec.unified_name,
                    server_name=spec.server_name,
                    ok=False,
                    output=text,
                    error_category="business_error",
                    duration_ms=duration_s * 1000.0,
                    attempts=attempts,
                    retries=retries_recorded,
                )

            TOOL_CALL_COUNTER.labels(tool_name=spec.unified_name, outcome="success").inc()
            logger.info(
                "tool_call_success",
                extra={
                    "tool_name": spec.unified_name,
                    "server_name": spec.server_name,
                    "duration_seconds": round(duration_s, 3),
                },
            )
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=True,
                output=text,
                error_category=None,
                duration_ms=duration_s * 1000.0,
                attempts=attempts,
                retries=retries_recorded,
            )

        except TimeoutError as exc:
            duration_s = time.monotonic() - start
            TOOL_CALL_DURATION.labels(tool_name=spec.unified_name).observe(duration_s)
            TOOL_TIMEOUT_COUNTER.labels(tool_name=spec.unified_name).inc()
            TOOL_CALL_COUNTER.labels(tool_name=spec.unified_name, outcome="mcp_error").inc()

            if not spec.read_only:
                err_cat = "write_uncertain"
                msg = (
                    f"Error: Write tool '{spec.unified_name}' timed out after {self.timeout_seconds}s; "
                    "execution outcome is uncertain and was NOT automatically retried."
                )
            else:
                err_cat = "timeout"
                msg = f"Error: Tool '{spec.unified_name}' timed out - {exc}"

            logger.error(
                "tool_call_timeout",
                extra={
                    "tool_name": spec.unified_name,
                    "server_name": spec.server_name,
                    "read_only": spec.read_only,
                    "error_category": err_cat,
                },
            )
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=msg,
                error_category=err_cat,
                duration_ms=duration_s * 1000.0,
                attempts=retries_recorded + 1,
                retries=retries_recorded,
            )

        except Exception as exc:
            duration_s = time.monotonic() - start
            TOOL_CALL_DURATION.labels(tool_name=spec.unified_name).observe(duration_s)
            TOOL_CALL_COUNTER.labels(tool_name=spec.unified_name, outcome="mcp_error").inc()
            logger.error(
                "tool_call_mcp_error",
                extra={
                    "tool_name": spec.unified_name,
                    "server_name": spec.server_name,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            return ToolExecutionResult(
                tool_call_id=req.tool_call_id,
                tool_name=spec.unified_name,
                server_name=spec.server_name,
                ok=False,
                output=f"Error: Tool '{spec.unified_name}' failed - {type(exc).__name__}: {exc}",
                error_category="mcp_error",
                duration_ms=duration_s * 1000.0,
                attempts=retries_recorded + 1,
                retries=retries_recorded,
            )

    async def execute_batch(
        self,
        requests: list[ToolExecutionRequest],
        *,
        role: str,
        candidate_tools: set[str] | None = None,
        concurrency_limit: int | None = None,
    ) -> BatchExecutionSummary:
        """Executes independent tool calls in a turn under a bounded semaphore."""
        wall_start = time.monotonic()
        limit = max(1, int(concurrency_limit if concurrency_limit is not None else self.max_concurrency))
        sem = asyncio.Semaphore(limit)

        in_flight = 0
        max_in_flight = 0

        async def _run_bounded(req: ToolExecutionRequest) -> ToolExecutionResult:
            nonlocal in_flight, max_in_flight
            async with sem:
                in_flight += 1
                if in_flight > max_in_flight:
                    max_in_flight = in_flight
                try:
                    return await self.execute_one(
                        req,
                        role=role,
                        candidate_tools=candidate_tools,
                    )
                finally:
                    in_flight -= 1

        results = list(await asyncio.gather(*(_run_bounded(r) for r in requests)))
        wall_ms = (time.monotonic() - wall_start) * 1000.0
        any_out = any(r.error_category == "out_of_candidate" for r in results)
        denied = [r.tool_name for r in results if r.error_category == "auth_denied"]
        return BatchExecutionSummary(
            results=results,
            max_in_flight=max_in_flight,
            wall_duration_ms=wall_ms,
            any_out_of_candidate=any_out,
            denied_tools=denied,
        )
