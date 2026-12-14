# Phase 8: Logging & Monitoring (OpenTelemetry, Prometheus)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 8-la namma agent-oda internal behavior-ஐ **observable** ஆக்கினோம் — `print()` statements-ஐ replace பண்ணி, production-grade structured logging + metrics add பண்ணோம்.

1. Dependencies install பண்ணோம்: `opentelemetry-api`, `opentelemetry-sdk`, `prometheus-client`, `python-json-logger`
2. **`observability/logger.py`** create பண்ணோம்:
   - `contextvars.ContextVar` vaзhi **automatic request ID tracking** — ஒரு request-ஐ manually parameter-ஆ pass பண்ணாம, invisible-ஆ ella logs-லும் attach aагும்
   - `JsonFormatter` vaзhi ella logs-ஐயும் **structured JSON** format-ல output பண்ணும் (searchable, parseable — raw text logs-ஐ vіда better)
3. **`observability/metrics.py`** create பண்ணோம் — Prometheus-compatible metrics:
   - `TOOL_CALL_COUNTER` — ovvoru tool, எத்தனை முறை success/error-ஆ call aаyíрус்cு
   - `TOOL_CALL_DURATION` — ovvoru tool call, எவ்வளவு நேரம் eduттус்cு (histogram)
   - `LLM_CALL_COUNTER` — Ollama calls success/error breakdown
   - `AUTH_FAILURE_COUNTER` — authentication/authorization failures track பண்ணுthு
   - `start_metrics_server()` — background HTTP server, `/metrics` endpoint expose பண்ணும் (Prometheus scrape பண்ண idha use பண்ணும், Phase 11-ல Docker-ஓடா connect பண்ணுவோம்)
4. **`agent/agent_core.py`** முழுக்க update பண்ணோம் — ella `print()` debug statements-ஐயும் `logger.info()`/`logger.warning()`/`logger.error()` calls-ஆ மாற்றி, ஒவ்வொரு key event-க்கும் (server connect, tool success/failure, auth success/failure, request complete) metrics increment/observe பண்ணும்படி add பண்ணோம்
5. Live test பண்ணோம் — JSON logs terminal-ல correctly structured-ஆ kaанுthு (`request_id` ella events-லும் consistent-ஆ), Prometheus `/metrics` endpoint browser-ல correctly custom metrics kaатுthу

**Concept Recap (Analogy):** Structured Logging = handwritten notebook-க்கு பதிலா, digital searchable database-ல events log பண்ணுவது. Metrics (Prometheus) = "இன்று எத்தனை orders, average wait time enna, எத்தனை fail aаиyíрус்cு" nு real-time dashboard numbers. Tracing (OpenTelemetry, future) = ஒரு order-oda full journey (kitchen-க்கு எப்போ போச்சு, எப்போ ready aаyíрус்cு) track பண்ணுவது.

---

## 2. Errors Faced & How We Solved Them

**Idhே phase-ல எந்த runtime error-um வரல்** — logger, metrics module, agent integration — எல்லாம் first-try-லேயே clean-ah run aаyíрус்cு.

**📌 Idhு eppadi possible aаyíрус்cு:** Namma Phase 1-லேயே `--prefer-binary` flag establish பண்ணி vைச்சிருந்தோம் (Windows-ல heavy packages install பண்ண), and ella files-ஐயும் run பண்ணும் முன்னாடி `python -m py_compile` vaзhi syntax verify பண்ணிக்கிட்டோம் — idhே discipline continue பண்ணுவது error-free runs-ஐ maintain பண்ண உதவுthु.

---

## 3. Final Working Code

### `observability/logger.py`

```python
"""
Structured Logger - JSON-formatted logging with request ID tracking.
Phase 8: Replaces print() statements with proper, searchable, structured logs.
"""

import logging
import uuid
import contextvars
from pythonjsonlogger import jsonlogger

request_id_var = contextvars.ContextVar("request_id", default="no-request-id")


class RequestIdFilter(logging.Filter):
    """Injects the current request_id into every log record automatically."""
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True


def setup_logger(name: str = "agent") -> logging.Logger:
    """
    Creates a logger that outputs structured JSON logs to the console.
    Each log line includes: timestamp, level, message, request_id, and
    any extra fields passed in.
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s"
    )
    handler.setFormatter(formatter)
    handler.addFilter(RequestIdFilter())

    logger.addHandler(handler)
    return logger


def new_request_id() -> str:
    """Generates a new short request ID and sets it as the current context."""
    req_id = str(uuid.uuid4())[:8]
    request_id_var.set(req_id)
    return req_id


logger = setup_logger()
```

### `observability/metrics.py`

```python
"""
Metrics - Prometheus-compatible metrics for monitoring agent behavior.
Phase 8: Counters and histograms for tool calls, LLM calls, and errors.
"""

from prometheus_client import Counter, Histogram, start_http_server

TOOL_CALL_COUNTER = Counter(
    "agent_tool_calls_total",
    "Total number of tool calls made by the agent",
    ["tool_name", "outcome"]
)

TOOL_CALL_DURATION = Histogram(
    "agent_tool_call_duration_seconds",
    "Time taken to execute a tool call",
    ["tool_name"]
)

LLM_CALL_COUNTER = Counter(
    "agent_llm_calls_total",
    "Total number of LLM API calls made by the agent",
    ["outcome"]
)

AUTH_FAILURE_COUNTER = Counter(
    "agent_auth_failures_total",
    "Total number of authentication or authorization failures",
    ["failure_type"]
)


def start_metrics_server(port: int = 8000):
    """
    Starts a background HTTP server that exposes metrics at /metrics
    in Prometheus's scrape format. Prometheus (Phase 11, in Docker)
    will poll this endpoint periodically.
    """
    start_http_server(port)
    print(f"[Metrics] Prometheus metrics available at http://localhost:{port}/metrics")
```

### `agent/agent_core.py` (Logging + Metrics Integration — Key Parts)

```python
"""
Agent Core - Connects a local LLM (via Ollama) to MULTIPLE MCP servers.
Phase 8: Added structured logging (JSON, request IDs) and Prometheus metrics.
"""

import asyncio
import json
import time
import httpx
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tools.retry_utils import with_retry, with_timeout
from auth.auth_manager import AuthManager, AuthenticationError, AuthorizationError
from observability.logger import logger, new_request_id
from observability.metrics import (
    TOOL_CALL_COUNTER, TOOL_CALL_DURATION, LLM_CALL_COUNTER,
    AUTH_FAILURE_COUNTER, start_metrics_server
)

# ... (OLLAMA_URL, SERVER_CONFIGS, convert_mcp_tools_to_ollama_format unchanged) ...

@with_retry(max_attempts=3, base_delay=1.0)
async def call_ollama(messages, tools):
    payload = {"model": OLLAMA_MODEL, "messages": messages, "tools": tools, "stream": False}

    async def _do_call():
        async with httpx.AsyncClient(timeout=120.0) as http_client:
            response = await http_client.post(OLLAMA_URL, json=payload)
            response.raise_for_status()
            return response.json()

    try:
        result = await with_timeout(_do_call(), OLLAMA_CALL_TIMEOUT_SECONDS, "Ollama chat call")
        LLM_CALL_COUNTER.labels(outcome="success").inc()
        return result
    except Exception:
        LLM_CALL_COUNTER.labels(outcome="error").inc()
        raise


async def connect_all_servers(exit_stack: AsyncExitStack):
    sessions, tool_to_server, all_tools = {}, {}, []
    for server_name, params in SERVER_CONFIGS.items():
        read_stream, write_stream = await exit_stack.enter_async_context(stdio_client(params))
        session = await exit_stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()
        sessions[server_name] = session
        tools_response = await session.list_tools()
        for tool in tools_response.tools:
            tool_to_server[tool.name] = server_name
        all_tools.extend(tools_response.tools)
        logger.info("server_connected", extra={"server_name": server_name, "tool_count": len(tools_response.tools)})
    return sessions, tool_to_server, convert_mcp_tools_to_ollama_format(all_tools)


@with_retry(max_attempts=2, base_delay=1.0)
async def execute_single_tool_call(session, tool_name, tool_input, server_name):
    start_time = time.monotonic()

    async def _do_call():
        return await session.call_tool(tool_name, arguments=tool_input)

    try:
        tool_result = await with_timeout(
            _do_call(), TOOL_CALL_TIMEOUT_SECONDS, f"tool call '{tool_name}' on {server_name}"
        )
        duration = time.monotonic() - start_time
        TOOL_CALL_COUNTER.labels(tool_name=tool_name, outcome="success").inc()
        TOOL_CALL_DURATION.labels(tool_name=tool_name).observe(duration)

        result_text = "".join(
            block.text for block in tool_result.content if block.type == "text"
        )
        logger.info("tool_call_success", extra={
            "tool_name": tool_name, "server_name": server_name, "duration_seconds": round(duration, 3)
        })
        return result_text

    except Exception as e:
        duration = time.monotonic() - start_time
        TOOL_CALL_COUNTER.labels(tool_name=tool_name, outcome="error").inc()
        TOOL_CALL_DURATION.labels(tool_name=tool_name).observe(duration)
        logger.error("tool_call_failed", extra={
            "tool_name": tool_name, "server_name": server_name,
            "duration_seconds": round(duration, 3), "error": str(e)
        })
        raise


async def run_agent(user_message: str, api_key: str):
    req_id = new_request_id()
    logger.info("request_started", extra={"user_message": user_message})

    auth_manager = AuthManager()
    try:
        role = auth_manager.authenticate(api_key)
        logger.info("authentication_success", extra={"role": role})
    except AuthenticationError as e:
        AUTH_FAILURE_COUNTER.labels(failure_type="authentication").inc()
        logger.warning("authentication_failed", extra={"reason": str(e)})
        print(f"[Auth Error] {e}")
        return

    async with AsyncExitStack() as exit_stack:
        sessions, tool_to_server, ollama_tools = await connect_all_servers(exit_stack)
        messages = [{"role": "user", "content": user_message}]
        result = await call_ollama(messages, ollama_tools)
        assistant_message = result["message"]
        tool_calls = assistant_message.get("tool_calls")

        if tool_calls:
            messages.append(assistant_message)
            call_tasks, call_metadata = [], []

            for tool_call in tool_calls:
                tool_name = tool_call["function"]["name"]
                tool_input = tool_call["function"]["arguments"]
                if isinstance(tool_input, str):
                    tool_input = json.loads(tool_input)

                try:
                    auth_manager.authorize(role, tool_name)
                except AuthorizationError as e:
                    AUTH_FAILURE_COUNTER.labels(failure_type="authorization").inc()
                    logger.warning("authorization_denied", extra={"role": role, "tool_name": tool_name})
                    call_tasks.append(asyncio.sleep(0, result=f"Error: Access denied - {e}"))
                    call_metadata.append(tool_name)
                    continue

                server_name = tool_to_server.get(tool_name)
                if not server_name:
                    call_tasks.append(asyncio.sleep(0, result=f"Error: No server found for tool '{tool_name}'"))
                else:
                    session = sessions[server_name]
                    call_tasks.append(execute_single_tool_call(session, tool_name, tool_input, server_name))
                call_metadata.append(tool_name)

            results = await asyncio.gather(*call_tasks, return_exceptions=True)
            for tool_name, result_text in zip(call_metadata, results):
                if isinstance(result_text, Exception):
                    result_text = f"Error: Tool '{tool_name}' failed - {type(result_text).__name__}: {result_text}"
                messages.append({"role": "tool", "content": result_text})

            final_result = await call_ollama(messages, ollama_tools)
            logger.info("request_completed", extra={"request_id": req_id})
            print(f"Agent: {final_result['message']['content']}")
        else:
            logger.info("request_completed_no_tools", extra={"request_id": req_id})
            print(f"Agent: {assistant_message['content']}")


async def run_all_tests():
    start_metrics_server(port=8000)
    await asyncio.sleep(0.5)
    await run_agent("Read the contents of test.txt", api_key="devkey123")
    await run_agent("How many employees are in the database?", api_key="adminkey456")
    print("\n[Metrics server still running - visit http://localhost:8000/metrics to view]")
    print("[Press Ctrl+C to stop]")
    await asyncio.sleep(300)


if __name__ == "__main__":
    asyncio.run(run_all_tests())
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Install observability dependencies
pip install opentelemetry-api opentelemetry-sdk prometheus-client python-json-logger --prefer-binary
pip freeze > requirements.txt

:: Create observability module
mkdir observability
type nul > observability\__init__.py
type nul > observability\logger.py
type nul > observability\metrics.py
notepad observability\logger.py
notepad observability\metrics.py

:: Update agent_core.py with logging + metrics integration
notepad agent\agent_core.py

:: Syntax check
python -m py_compile observability\logger.py
python -m py_compile observability\metrics.py
python -m py_compile agent\agent_core.py

:: Run (starts a live metrics server, stays running for 300s)
python -m agent.agent_core
```

**Viewing metrics:** Browser-ல `http://localhost:8000/metrics` open பண்ணுங்க (agent running-ஆ இருக்கும் போதே, separate tab-ல). Test முடிஞ்ச apparம், terminal-ல **Ctrl+C** pண்ணி server stop பண்ணுங்க.

---

## 5. Verified Output

**Structured JSON Logs (terminal):**
```json
{"asctime": "2026-08-15 21:35:50,085", "levelname": "INFO", "name": "agent", "request_id": "7835a18b", "message": "server_connected", "server_name": "github-server", "tool_count": 2}
{"asctime": "2026-08-15 21:36:02,261", "levelname": "INFO", "name": "agent", "request_id": "7835a18b", "message": "tool_call_success", "tool_name": "run_query", "server_name": "sql-server", "duration_seconds": 0.0}
{"asctime": "2026-08-15 21:36:05,073", "levelname": "INFO", "name": "agent", "request_id": "7835a18b", "message": "request_completed"}
Agent: The database contains 3 employees.
```

**Prometheus Metrics Endpoint (`http://localhost:8000/metrics`):**
```
# HELP agent_tool_calls_total Total number of tool calls made by the agent
# TYPE agent_tool_calls_total counter
# HELP agent_tool_call_duration_seconds Time taken to execute a tool call
# TYPE agent_tool_call_duration_seconds histogram
# HELP agent_llm_calls_total Total number of LLM API calls made by the agent
# TYPE agent_llm_calls_total counter
# HELP agent_auth_failures_total Total number of authentication or authorization failures
# TYPE agent_auth_failures_total counter
```

✅ Confirmed: JSON structured logs correctly include `request_id` consistently across every event within a single request (enabling full request-tracing via log search). Custom Prometheus metrics (`agent_tool_calls_total`, `agent_tool_call_duration_seconds`, `agent_llm_calls_total`, `agent_auth_failures_total`) are correctly registered and exposed at `/metrics` in Prometheus scrape format.

---

## 6. Important Notes / Warnings for Future Reference

- ✅ **`request_id` via `contextvars`** — idhு async code-க்கு specifically designed pattern; normal global variable use பண்ணினா, parallel requests-ல request IDs mix aаyíруவanаm். `contextvars` ஒவ்வொரு async task-க்கும் தனித்தனி "context" maintain பண்ணும்.
- ✅ **JSON logs vs print()** — production-ல idha log aggregation tools (e.g., ELK stack, Grafana Loki, CloudWatch)-ல feed பண்ணி, search/filter/alert பண்ண முடியும். Plain `print()`-ல idhு சாத்தியம் இல்ல.
- ✅ **`TOOL_CALL_DURATION` histogram** — future-ல Grafana dashboard (Phase 11)-ல idha vைச்சு "p95 latency per tool" maadிரி graphs build பண்ணலாம்.
- ⚠️ **Idhே phase-ல OpenTelemetry tracing full-ஆ implement பண்ணல** — dependencies install பண்ணிருக்கோம் (`opentelemetry-api`, `opentelemetry-sdk`), aana namma custom `request_id` logging-ஏ basic tracing role pண்ணுthு தற்போதைக்கு. Full distributed tracing (spans, trace exporters to Jaeger/Tempo) **Phase 11 Docker/Kubernetes setup-ஓடா** சேர்த்து implement பண்ணலாம் (idhுக்கு usually ஒரு tracing backend infra தேவை).
- ⚠️ **`start_metrics_server(port=8000)`** — idhு agent process-ஓடேயே ஒரு background HTTP server run பண்ணுறது. Production-ல idha separate deployment (Docker container, Kubernetes sidecar) ஆக நடத்துவது common — Phase 11-ல idha revisit பண்ணுவோம்.
- 📌 `await asyncio.sleep(300)` — idhு testing convenience mattum (metrics server-ஐ 5 நிமிடம் alive vைச்சிருக்க). Real production deployment-ல, agent server continuously run aагும் (e.g., FastAPI web server-ஆ), idhே maадиரி sleep தேவை இல்ல.

---

## 7. Next Phase

**Phase 9:** Security Hardening + Error Handling — ippo namma `run_python` tool **basic restricted builtins** vைச்சிருக்கு mattum, aana proper sandboxing இல்ல (file access block பண்ணல, timeout limits tool-level-ல இல்ல, resource limits இல்ல). Phase 9-ல subprocess isolation, input validation (SQL injection-type attacks-ஐ SQL tool-ல தடுக்குவது), rate limiting, and comprehensive edge-case error handling add பண்ணுவோம்.
