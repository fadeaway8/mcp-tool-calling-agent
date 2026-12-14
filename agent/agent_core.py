"""
Agent Core (Day 1, Day 2, Day 4, Day 6).

Connects an OpenAI-compatible LLM (default Qwen) to multiple MCP servers over
stdio, enforces API-key auth & async Redis rate limiting, performs permission-aware
dynamic tool routing, runs a budgeted multi-turn Think -> Act -> Observe loop,
and provides a CLI (--list-tools, --message, --routing, --json).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.executor import ToolExecutionRequest, ToolExecutor
from agent.llm_client import LLMClientError, OpenAICompatibleClient, TokenUsage
from agent.tool_registry import ToolRegistry
from agent.tool_router import ROUTING_MODES, ToolRouter, detect_insufficiency_signal
from auth.auth_manager import AuthManager, AuthenticationError
from auth.redis_rate_limiter import AsyncRedisRateLimiter, redis_rate_limiter
from observability.logger import logger, new_request_id
from observability.metrics import (
    AUTH_FAILURE_COUNTER,
    LLM_CALL_COUNTER,
    LLM_TOKEN_COUNTER,
    start_metrics_server,
)
from servers.mock_server import load_tool_catalog

load_dotenv()


def build_server_configs(include_mock: bool | None = None) -> dict[str, StdioServerParameters]:
    py_exe = sys.executable
    configs: dict[str, StdioServerParameters] = {
        "file-server": StdioServerParameters(command=py_exe, args=["servers/file_server.py"], env=dict(os.environ)),
        "github-server": StdioServerParameters(command=py_exe, args=["servers/github_server.py"], env=dict(os.environ)),
        "sql-server": StdioServerParameters(command=py_exe, args=["servers/sql_server.py"], env=dict(os.environ)),
        "python-server": StdioServerParameters(command=py_exe, args=["servers/python_server.py"], env=dict(os.environ)),
    }
    use_mock = (
        include_mock
        if include_mock is not None
        else os.getenv("ENABLE_MOCK_SERVER", "false").strip().lower() in {"1", "true", "yes"}
    )
    if use_mock:
        configs["mock-server"] = StdioServerParameters(
            command=py_exe,
            args=["servers/mock_server.py"],
            env=dict(os.environ),
        )
    return configs


@dataclass
class AgentBudget:
    max_steps: int = 6
    max_tool_calls: int = 12
    max_duration_seconds: float = 120.0

    @classmethod
    def from_env(cls) -> "AgentBudget":
        return cls(
            max_steps=int(os.getenv("AGENT_MAX_STEPS", "6")),
            max_tool_calls=int(os.getenv("AGENT_MAX_TOOL_CALLS", "12")),
            max_duration_seconds=float(os.getenv("AGENT_MAX_DURATION_SECONDS", "120")),
        )


@dataclass
class AgentRunResult:
    status: str
    answer: str
    role: str
    routing_mode: str
    steps: int
    tool_calls_count: int
    usage: dict[str, int]
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    routing_trace: list[dict[str, Any]] = field(default_factory=list)
    expansions: int = 0
    retries: int = 0
    duration_ms: float = 0.0
    connection_ms: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "answer": self.answer,
            "role": self.role,
            "routing_mode": self.routing_mode,
            "steps": self.steps,
            "tool_calls_count": self.tool_calls_count,
            "usage": self.usage,
            "tool_trace": self.tool_trace,
            "routing_trace": self.routing_trace,
            "expansions": self.expansions,
            "retries": self.retries,
            "duration_ms": round(self.duration_ms, 2),
            "connection_ms": round(self.connection_ms, 2),
            "error": self.error,
        }


async def connect_all_servers(
    exit_stack: AsyncExitStack,
    *,
    server_configs: dict[str, StdioServerParameters] | None = None,
    auth_manager: AuthManager | None = None,
) -> tuple[dict[str, ClientSession], ToolRegistry, float]:
    """Connects to configured MCP servers over stdio and registers tools."""
    conn_start = time.monotonic()
    configs = server_configs if server_configs is not None else build_server_configs()
    sessions: dict[str, ClientSession] = {}
    registry = ToolRegistry()

    mock_meta_by_name: dict[str, dict[str, Any]] = {}
    if "mock-server" in configs:
        for entry in load_tool_catalog():
            mock_meta_by_name[entry["name"]] = entry

    for server_name, params in configs.items():
        read_stream, write_stream = await exit_stack.enter_async_context(stdio_client(params))
        session = await exit_stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()
        sessions[server_name] = session

        tools_response = await session.list_tools()
        ro_overrides: dict[str, bool] = {}
        role_overrides: dict[str, tuple[str, ...]] = {}
        if server_name == "mock-server":
            for tool in tools_response.tools:
                meta = mock_meta_by_name.get(tool.name, {})
                ro_overrides[tool.name] = bool(meta.get("read_only", True))
                role_overrides[tool.name] = tuple(meta.get("roles", ["developer", "admin"]))

        specs = registry.register_mcp_tools(
            server_name=server_name,
            mcp_tools=tools_response.tools,
            read_only_overrides=ro_overrides or None,
            role_overrides=role_overrides or None,
        )
        if auth_manager is not None and server_name == "mock-server":
            for spec in specs:
                if spec.allowed_roles:
                    auth_manager.register_tool_permissions(spec.unified_name, spec.allowed_roles)

        logger.info(
            "server_connected",
            extra={"server_name": server_name, "tool_count": len(tools_response.tools)},
        )

    connection_ms = (time.monotonic() - conn_start) * 1000.0
    return sessions, registry, connection_ms


SYSTEM_PROMPT = (
    "You are an engineering MCP assistant. Solve the user's request step by step "
    "using ONLY the tools provided in the current turn. "
    "Read specification files or inspect database schemas before querying if unsure. "
    "If a tool returns an error (such as SQL column error, validation error, or access denied), "
    "read the error carefully and adjust your query or explain the permission boundary clearly. "
    "Always report exact numeric values and cite the raw evidence retrieved from tools."
)


async def run_agent_loop(
    *,
    user_message: str,
    role: str,
    llm_client: OpenAICompatibleClient | Any,
    registry: ToolRegistry,
    auth_manager: AuthManager,
    executor: ToolExecutor,
    router: ToolRouter,
    routing_mode: str = "adaptive",
    budget: AgentBudget | None = None,
    max_expansions: int = 1,
    connection_ms: float = 0.0,
) -> AgentRunResult:
    """Executes the budgeted multi-turn Think -> Act -> Observe agent loop."""
    loop_start = time.monotonic()
    cfg_budget = budget or AgentBudget()
    total_usage = TokenUsage()
    tool_trace: list[dict[str, Any]] = []
    routing_trace: list[dict[str, Any]] = []

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    steps = 0
    total_calls = 0
    total_retries = 0
    expansions = 0
    adaptive_expanded = False
    recent_feedback = ""
    current_subtask = ""

    while True:
        elapsed = time.monotonic() - loop_start
        if elapsed >= cfg_budget.max_duration_seconds:
            return AgentRunResult(
                status="budget_exhausted_time",
                answer="Execution stopped: time budget exhausted before completion.",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=elapsed * 1000.0,
                connection_ms=connection_ms,
            )

        if steps >= cfg_budget.max_steps:
            return AgentRunResult(
                status="budget_exhausted_steps",
                answer="Execution stopped: maximum decision steps reached.",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
            )

        try:
            decision = await router.route(
                role=role,
                mode=routing_mode,
                user_message=user_message,
                current_subtask=current_subtask,
                recent_feedback=recent_feedback,
                expanded=adaptive_expanded,
            )
        except LLMClientError as exc:
            return AgentRunResult(
                status="routing_error",
                answer=f"Tool routing failed: {exc}",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
                error=str(exc),
            )
        candidate_set = set(decision.candidate_tools)
        openai_tools = registry.to_openai_tools(decision.candidate_tools)

        steps += 1
        try:
            llm_resp = await llm_client.chat_completions(messages=messages, tools=openai_tools or None)
            LLM_CALL_COUNTER.labels(outcome="success").inc()
        except LLMClientError as exc:
            LLM_CALL_COUNTER.labels(outcome="error").inc()
            return AgentRunResult(
                status="llm_error",
                answer=f"LLM request failed: {exc}",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
                error=str(exc),
            )

        total_usage.add(llm_resp.usage)
        LLM_TOKEN_COUNTER.labels(token_type="prompt").inc(llm_resp.usage.prompt_tokens)
        LLM_TOKEN_COUNTER.labels(token_type="completion").inc(llm_resp.usage.completion_tokens)

        selected_names = [tc.name for tc in llm_resp.tool_calls]
        step_route_record: dict[str, Any] = {
            "step": steps,
            "mode": decision.mode,
            "k_used": decision.k_used,
            "expanded": decision.expanded,
            "retrieval_latency_ms": round(decision.retrieval_latency_ms, 2),
            "embedding_model": decision.embedding_model,
            "candidate_tools": list(decision.candidate_tools),
            "selected_tools": selected_names,
            "insufficiency_signal": None,
        }

        if not llm_resp.tool_calls:
            signal = None
            if routing_mode == "adaptive" and not adaptive_expanded and expansions < max_expansions:
                signal = detect_insufficiency_signal(
                    assistant_text=llm_resp.content,
                    no_tool_calls=True,
                )
            if signal:
                step_route_record["insufficiency_signal"] = signal
                routing_trace.append(step_route_record)
                adaptive_expanded = True
                expansions += 1
                messages.append(llm_resp.raw_message)
                messages.append(
                    {
                        "role": "user",
                        "content": "Additional authorized tools have been expanded into your candidate list. Please re-evaluate and call the needed tool if available.",
                    }
                )
                recent_feedback = f"Adaptive expansion triggered: {signal}"
                continue

            routing_trace.append(step_route_record)
            return AgentRunResult(
                status="completed",
                answer=llm_resp.content,
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
            )

        remaining_calls = cfg_budget.max_tool_calls - total_calls
        if remaining_calls <= 0:
            routing_trace.append(step_route_record)
            return AgentRunResult(
                status="budget_exhausted_calls",
                answer="Execution stopped: maximum tool call budget exhausted.",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
            )

        calls_this_turn = llm_resp.tool_calls[:remaining_calls]
        truncated_by_budget = len(llm_resp.tool_calls) > remaining_calls

        messages.append(llm_resp.raw_message)

        exec_requests = [
            ToolExecutionRequest(
                tool_call_id=tc.id,
                tool_name=tc.name,
                arguments=tc.arguments,
                parse_error=tc.parse_error,
            )
            for tc in calls_this_turn
        ]
        batch_summary = await executor.execute_batch(
            exec_requests,
            role=role,
            candidate_tools=candidate_set,
        )

        total_calls += len(batch_summary.results)
        error_categories: list[str] = []
        feedback_snippets: list[str] = []

        for res in batch_summary.results:
            total_retries += res.retries
            trace_entry = res.to_trace_dict()
            trace_entry["step"] = steps
            tool_trace.append(trace_entry)

            if res.error_category:
                error_categories.append(res.error_category)
            feedback_snippets.append(f"{res.tool_name}: {res.output[:160]}")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": res.tool_call_id,
                    "name": res.tool_name,
                    "content": res.output,
                }
            )

        # Handle truncated calls if budget was hit mid-turn so message history stays valid
        if truncated_by_budget:
            for skipped in llm_resp.tool_calls[remaining_calls:]:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": skipped.id,
                        "name": skipped.name,
                        "content": "Error: Tool call budget exhausted.",
                    }
                )
            routing_trace.append(step_route_record)
            return AgentRunResult(
                status="budget_exhausted_calls",
                answer="Execution stopped: maximum tool call budget reached.",
                role=role,
                routing_mode=routing_mode,
                steps=steps,
                tool_calls_count=total_calls,
                usage=total_usage.to_dict(),
                tool_trace=tool_trace,
                routing_trace=routing_trace,
                expansions=expansions,
                retries=total_retries,
                duration_ms=(time.monotonic() - loop_start) * 1000.0,
                connection_ms=connection_ms,
            )

        signal = None
        if routing_mode == "adaptive" and not adaptive_expanded and expansions < max_expansions:
            signal = detect_insufficiency_signal(
                out_of_candidate_error=batch_summary.any_out_of_candidate,
                assistant_text=llm_resp.content,
                tool_error_categories=error_categories,
            )
            if signal:
                step_route_record["insufficiency_signal"] = signal
                adaptive_expanded = True
                expansions += 1

        routing_trace.append(step_route_record)
        recent_feedback = " | ".join(feedback_snippets)
        current_subtask = f"已调用工具 {', '.join(selected_names)}，根据返回结果继续处理或输出最终结论"


async def run_agent(
    user_message: str,
    api_key: str,
    *,
    routing_mode: str = "adaptive",
    include_mock: bool | None = None,
    budget: AgentBudget | None = None,
    rate_limiter: AsyncRedisRateLimiter | None = None,
) -> AgentRunResult:
    req_id = new_request_id()
    logger.info("request_started", extra={"user_message": user_message, "routing_mode": routing_mode})

    auth_manager = AuthManager()
    try:
        role = auth_manager.authenticate(api_key)
        logger.info("authentication_success", extra={"role": role})
    except AuthenticationError as exc:
        AUTH_FAILURE_COUNTER.labels(failure_type="authentication").inc()
        logger.warning("authentication_failed", extra={"reason": str(exc)})
        return AgentRunResult(
            status="auth_error",
            answer=f"[Auth Error] {exc}",
            role="anonymous",
            routing_mode=routing_mode,
            steps=0,
            tool_calls_count=0,
            usage=TokenUsage().to_dict(),
            error=str(exc),
        )

    limiter = rate_limiter or redis_rate_limiter
    decision = await limiter.check(api_key)
    if not decision.allowed:
        logger.warning("rate_limit_exceeded", extra={"role": role})
        return AgentRunResult(
            status="rate_limited",
            answer="[Rate Limit] Too many requests. Please wait before trying again.",
            role=role,
            routing_mode=routing_mode,
            steps=0,
            tool_calls_count=0,
            usage=TokenUsage().to_dict(),
            error="Rate limit exceeded",
        )

    server_configs = build_server_configs(include_mock=include_mock)
    max_concurrency = int(os.getenv("AGENT_TOOL_CONCURRENCY", "4"))
    timeout_seconds = float(os.getenv("TOOL_CALL_TIMEOUT_SECONDS", "15"))

    async with AsyncExitStack() as exit_stack:
        sessions, registry, connection_ms = await connect_all_servers(
            exit_stack,
            server_configs=server_configs,
            auth_manager=auth_manager,
        )
        executor = ToolExecutor(
            registry=registry,
            auth_manager=auth_manager,
            sessions=sessions,
            max_concurrency=max_concurrency,
            timeout_seconds=timeout_seconds,
        )
        async with OpenAICompatibleClient() as llm_client:
            provider = (os.getenv("EMBEDDING_PROVIDER") or "openai").strip().lower()
            embed_fn = None if provider != "openai" else llm_client.create_embeddings
            router = ToolRouter(
                registry=registry,
                auth_manager=auth_manager,
                embed_fn=embed_fn,
                embedding_model=llm_client.embedding_model if embed_fn else None,
            )
            result = await run_agent_loop(
                user_message=user_message,
                role=role,
                llm_client=llm_client,
                registry=registry,
                auth_manager=auth_manager,
                executor=executor,
                router=router,
                routing_mode=routing_mode,
                budget=budget or AgentBudget.from_env(),
                connection_ms=connection_ms,
            )

    logger.info("request_completed", extra={"request_id": req_id, "status": result.status})
    return result


async def list_registered_tools(include_mock: bool | None = None) -> list[dict[str, Any]]:
    auth_manager = AuthManager()
    server_configs = build_server_configs(include_mock=include_mock)
    async with AsyncExitStack() as exit_stack:
        _, registry, _ = await connect_all_servers(
            exit_stack,
            server_configs=server_configs,
            auth_manager=auth_manager,
        )
        return [
            {
                "unified_name": spec.unified_name,
                "server_name": spec.server_name,
                "local_name": spec.local_name,
                "read_only": spec.read_only,
                "description": spec.description,
            }
            for spec in registry.list_tools()
        ]


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MCP Tool-Calling Agent CLI")
    parser.add_argument("--list-tools", action="store_true", help="Connect to MCP servers and print discovered tools")
    parser.add_argument("--message", type=str, help="User prompt to execute through the agent loop")
    parser.add_argument("--api-key", type=str, default=os.getenv("DEFAULT_AGENT_API_KEY", "devkey123"), help="API key for auth & role")
    parser.add_argument("--routing", type=str, choices=ROUTING_MODES, default="adaptive", help="Tool routing mode")
    parser.add_argument("--include-mock", action="store_true", help="Include mock-server catalog tools")
    parser.add_argument("--json", action="store_true", help="Output structured JSON run result")
    parser.add_argument("--serve-metrics", action="store_true", help="Start Prometheus HTTP server on METRICS_PORT")
    return parser


async def _async_main(args: argparse.Namespace) -> int:
    if args.serve_metrics:
        start_metrics_server(port=int(os.getenv("METRICS_PORT", "8000")))

    if args.list_tools:
        tools = await list_registered_tools(include_mock=args.include_mock or None)
        if args.json:
            print(json.dumps(tools, ensure_ascii=False, indent=2))
        else:
            print(f"Discovered {len(tools)} MCP tool(s):")
            for t in tools:
                rw = "read-only" if t["read_only"] else "write"
                print(f"- {t['unified_name']} [{t['server_name']}.{t['local_name']}, {rw}]: {t['description']}")
        return 0

    if not args.message:
        print("Provide --list-tools or --message '...'. Use --help for options.")
        return 1

    try:
        result = await run_agent(
            user_message=args.message,
            api_key=args.api_key,
            routing_mode=args.routing,
            include_mock=args.include_mock or None,
        )
    finally:
        await redis_rate_limiter.close()

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"[Status] {result.status} | [Role] {result.role} | [Routing] {result.routing_mode}")
        print(
            f"[Steps] {result.steps} | [Tool Calls] {result.tool_calls_count} | "
            f"[Tokens] total={result.usage['total_tokens']} "
            f"(in={result.usage['prompt_tokens']}, out={result.usage['completion_tokens']}) | "
            f"[Duration] {result.duration_ms:.1f}ms"
        )
        print(f"\nAgent:\n{result.answer}")
    return 0 if result.status == "completed" else 2


def main() -> None:
    parser = _build_arg_parser()
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_async_main(args)))


if __name__ == "__main__":
    main()
