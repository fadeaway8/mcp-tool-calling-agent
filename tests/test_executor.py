"""Unit tests for bounded concurrency ToolExecutor and retry/timeout policies (Day 6)."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agent.executor import ToolExecutionRequest, ToolExecutor
from agent.tool_registry import ToolRegistry
from auth.auth_manager import AuthManager


def _build_registry_and_auth():
    registry = ToolRegistry()
    auth = AuthManager()

    ro_schema = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    wr_schema = {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}

    s_ro = registry.register_tool("mock-server", "ro_op", "Read-only op", ro_schema, read_only=True)
    s_wr = registry.register_tool("mock-server", "wr_op", "Write op", wr_schema, read_only=False)
    auth.register_tool_permissions(s_ro.unified_name, ["developer", "admin"])
    auth.register_tool_permissions(s_wr.unified_name, ["admin"])
    return registry, auth


async def test_bounded_concurrency_and_partial_failure_isolation():
    registry, auth = _build_registry_and_auth()

    async def fake_call(session, local_name, args):
        await asyncio.sleep(0.05)
        if args["id"] == "bad":
            raise RuntimeError("boom")
        return f"ok:{args['id']}"

    executor = ToolExecutor(
        registry=registry,
        auth_manager=auth,
        sessions={"mock-server": object()},
        max_concurrency=2,
        timeout_seconds=1.0,
        max_attempts=1,
        call_fn=fake_call,
    )
    reqs = [
        ToolExecutionRequest("c1", "mock__ro_op", {"id": "1"}),
        ToolExecutionRequest("c2", "mock__ro_op", {"id": "bad"}),
        ToolExecutionRequest("c3", "mock__ro_op", {"id": "3"}),
        ToolExecutionRequest("c4", "mock__ro_op", {"id": "4"}),
        ToolExecutionRequest("c5", "mock__ro_op", {"id": "5"}),
    ]
    summary = await executor.execute_batch(reqs, role="developer", concurrency_limit=2)

    assert summary.max_in_flight <= 2
    assert summary.max_in_flight == 2
    assert summary.results[0].ok is True
    assert summary.results[1].ok is False
    assert summary.results[1].error_category == "mcp_error"
    assert all(summary.results[i].ok is True for i in (2, 3, 4))


async def test_retry_policy_skips_auth_validation_and_write_tools():
    registry, auth = _build_registry_and_auth()
    call_counts = {"ro": 0, "wr": 0}

    async def fake_call(session, local_name, args):
        if local_name == "ro_op":
            call_counts["ro"] += 1
            if call_counts["ro"] == 1:
                raise ConnectionError("transient glitch")
            return "recovered"
        if local_name == "wr_op":
            call_counts["wr"] += 1
            await asyncio.sleep(0.5)  # triggers timeout
            return "late"
        return "ok"

    executor = ToolExecutor(
        registry=registry,
        auth_manager=auth,
        sessions={"mock-server": object()},
        max_concurrency=4,
        timeout_seconds=0.05,
        max_attempts=3,
        retry_base_delay=0.01,
        call_fn=fake_call,
    )

    # Read-only transient ConnectionError retries and succeeds
    ro_res = await executor.execute_one(
        ToolExecutionRequest("1", "mock__ro_op", {"id": "x"}),
        role="developer",
    )
    assert ro_res.ok is True
    assert ro_res.retries == 1
    assert call_counts["ro"] == 2

    # Write tool timeout NEVER retries and reports write_uncertain
    wr_res = await executor.execute_one(
        ToolExecutionRequest("2", "mock__wr_op", {"note": "audit"}),
        role="admin",
    )
    assert wr_res.ok is False
    assert wr_res.error_category == "write_uncertain"
    assert wr_res.retries == 0
    assert call_counts["wr"] == 1

    # Auth error & validation error never execute or retry
    auth_res = await executor.execute_one(
        ToolExecutionRequest("3", "mock__wr_op", {"note": "audit"}),
        role="developer",
    )
    assert auth_res.error_category == "auth_denied"
    assert auth_res.attempts == 0

    val_res = await executor.execute_one(
        ToolExecutionRequest("4", "mock__ro_op", {}),
        role="developer",
    )
    assert val_res.error_category == "validation_error"
    assert val_res.attempts == 0
