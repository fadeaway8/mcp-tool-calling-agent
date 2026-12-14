"""
Prometheus Metrics (Day 2 & Day 6).

Distinguishes tool execution outcomes (success, business_error, mcp_error),
and tracks timeouts, retries, denials, rate limits, and LLM token usage.
"""

from prometheus_client import Counter, Histogram, start_http_server

TOOL_CALL_COUNTER = Counter(
    "agent_tool_calls_total",
    "Total number of tool calls made by the agent",
    ["tool_name", "outcome"],
)

TOOL_CALL_DURATION = Histogram(
    "agent_tool_call_duration_seconds",
    "Time taken to execute a tool call",
    ["tool_name"],
)

TOOL_TIMEOUT_COUNTER = Counter(
    "agent_tool_timeouts_total",
    "Total number of tool call timeouts",
    ["tool_name"],
)

TOOL_RETRY_COUNTER = Counter(
    "agent_tool_retries_total",
    "Total number of tool call retries",
    ["tool_name", "reason"],
)

TOOL_DENIED_COUNTER = Counter(
    "agent_tool_denied_total",
    "Total number of tool calls blocked before execution",
    ["tool_name", "reason"],
)

LLM_CALL_COUNTER = Counter(
    "agent_llm_calls_total",
    "Total number of LLM API calls made by the agent",
    ["outcome"],
)

LLM_TOKEN_COUNTER = Counter(
    "agent_llm_tokens_total",
    "Total LLM tokens consumed",
    ["token_type"],
)

AUTH_FAILURE_COUNTER = Counter(
    "agent_auth_failures_total",
    "Total number of authentication or authorization failures",
    ["failure_type"],
)

RATE_LIMIT_COUNTER = Counter(
    "agent_rate_limit_events_total",
    "Rate limiter outcomes including allowed, blocked, and redis_error",
    ["outcome"],
)


def start_metrics_server(port: int = 8000) -> None:
    """Starts the Prometheus metrics HTTP endpoint."""
    start_http_server(port)
    print(f"[Metrics] Prometheus metrics available at http://localhost:{port}/metrics")
