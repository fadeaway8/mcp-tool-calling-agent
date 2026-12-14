"""
Execution Concurrency Benchmark (Day 6).

Compares serial (concurrency=1) vs bounded parallel execution on a fixed
pre-generated tool plan using async fixed-delay MCP tools (mock-server).
Measures connection establishment time, pure tool execution time, and full
task duration (P50 / P95).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.executor import ToolExecutionRequest, ToolExecutor
from agent.tool_registry import ToolRegistry
from auth.auth_manager import AuthManager
from eval.run_eval import percentile
from servers.mock_server import load_tool_catalog


def build_fixed_plan(delay_ms: int = 150, count: int = 8) -> list[ToolExecutionRequest]:
    requests: list[ToolExecutionRequest] = []
    for idx in range(count):
        if idx % 2 == 0:
            requests.append(
                ToolExecutionRequest(
                    tool_call_id=f"bench_{idx}",
                    tool_name="mock__delay_echo",
                    arguments={"label": f"item_{idx}", "delay_ms": delay_ms},
                )
            )
        else:
            requests.append(
                ToolExecutionRequest(
                    tool_call_id=f"bench_{idx}",
                    tool_name="mock__delay_compute",
                    arguments={"task_id": f"task_{idx}", "delay_ms": delay_ms},
                )
            )
    return requests


async def run_benchmark(
    *,
    repeats: int = 30,
    concurrency: int = 4,
    delay_ms: int = 150,
    plan_size: int = 8,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    auth_manager = AuthManager()
    registry = ToolRegistry()

    mock_meta = {entry["name"]: entry for entry in load_tool_catalog()}
    params = StdioServerParameters(command=sys.executable, args=["servers/mock_server.py"])

    conn_start = time.monotonic()
    async with AsyncExitStack() as exit_stack:
        read_stream, write_stream = await exit_stack.enter_async_context(stdio_client(params))
        session = await exit_stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()
        connection_ms = (time.monotonic() - conn_start) * 1000.0

        tools_resp = await session.list_tools()
        ro_overrides = {t.name: bool(mock_meta.get(t.name, {}).get("read_only", True)) for t in tools_resp.tools}
        role_overrides = {
            t.name: tuple(mock_meta.get(t.name, {}).get("roles", ["developer", "admin"]))
            for t in tools_resp.tools
        }
        specs = registry.register_mcp_tools(
            "mock-server",
            tools_resp.tools,
            read_only_overrides=ro_overrides,
            role_overrides=role_overrides,
        )
        for spec in specs:
            if spec.allowed_roles:
                auth_manager.register_tool_permissions(spec.unified_name, spec.allowed_roles)

        executor = ToolExecutor(
            registry=registry,
            auth_manager=auth_manager,
            sessions={"mock-server": session},
            max_concurrency=concurrency,
            timeout_seconds=10.0,
        )
        plan = build_fixed_plan(delay_ms=delay_ms, count=plan_size)

        serial_exec_ms: list[float] = []
        parallel_exec_ms: list[float] = []
        max_in_flight_observed = 0

        for _ in range(repeats):
            serial_summary = await executor.execute_batch(plan, role="developer", concurrency_limit=1)
            serial_exec_ms.append(serial_summary.wall_duration_ms)

            parallel_summary = await executor.execute_batch(plan, role="developer", concurrency_limit=concurrency)
            parallel_exec_ms.append(parallel_summary.wall_duration_ms)
            if parallel_summary.max_in_flight > max_in_flight_observed:
                max_in_flight_observed = parallel_summary.max_in_flight

    serial_total_ms = [connection_ms + x for x in serial_exec_ms]
    parallel_total_ms = [connection_ms + x for x in parallel_exec_ms]

    report = {
        "tool_source": "mock-server (async fixed-delay MCP stdio tools)",
        "repeats": repeats,
        "concurrency": concurrency,
        "plan_size": plan_size,
        "delay_ms_per_call": delay_ms,
        "connection_ms": round(connection_ms, 2),
        "max_in_flight_observed": max_in_flight_observed,
        "serial": {
            "exec_p50_ms": round(percentile(serial_exec_ms, 50), 2),
            "exec_p95_ms": round(percentile(serial_exec_ms, 95), 2),
            "total_p50_ms": round(percentile(serial_total_ms, 50), 2),
            "total_p95_ms": round(percentile(serial_total_ms, 95), 2),
            "samples_exec_ms": [round(x, 2) for x in serial_exec_ms],
        },
        "parallel": {
            "exec_p50_ms": round(percentile(parallel_exec_ms, 50), 2),
            "exec_p95_ms": round(percentile(parallel_exec_ms, 95), 2),
            "total_p50_ms": round(percentile(parallel_total_ms, 50), 2),
            "total_p95_ms": round(percentile(parallel_total_ms, 95), 2),
            "samples_exec_ms": [round(x, 2) for x in parallel_exec_ms],
        },
    }
    report["speedup_exec_p95"] = round(
        report["serial"]["exec_p95_ms"] / max(0.01, report["parallel"]["exec_p95_ms"]),
        2,
    )

    target_path = Path(
        output_path or f"artifacts/benchmark_execution_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["artifact_path"] = str(target_path)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark serial vs bounded concurrent MCP tool execution")
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--delay-ms", type=int, default=150)
    parser.add_argument("--plan-size", type=int, default=8)
    parser.add_argument("--output", type=str, default=None)
    args = parser.parse_args()

    report = asyncio.run(
        run_benchmark(
            repeats=args.repeats,
            concurrency=args.concurrency,
            delay_ms=args.delay_ms,
            plan_size=args.plan_size,
            output_path=args.output,
        )
    )
    print(f"Connection ms: {report['connection_ms']}")
    print(f"Max in-flight observed: {report['max_in_flight_observed']} (limit={report['concurrency']})")
    print(
        f"Serial exec P50/P95: {report['serial']['exec_p50_ms']}ms / {report['serial']['exec_p95_ms']}ms | "
        f"Total P95: {report['serial']['total_p95_ms']}ms"
    )
    print(
        f"Parallel exec P50/P95: {report['parallel']['exec_p50_ms']}ms / {report['parallel']['exec_p95_ms']}ms | "
        f"Total P95: {report['parallel']['total_p95_ms']}ms"
    )
    print(f"Execution P95 speedup: {report['speedup_exec_p95']}x")
    print(f"Saved raw samples to: {report['artifact_path']}")


if __name__ == "__main__":
    main()
