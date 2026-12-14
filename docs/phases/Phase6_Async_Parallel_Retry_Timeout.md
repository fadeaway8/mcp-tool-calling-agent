# Phase 6: Async/Parallel Execution + Retry/Timeout Logic

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 6-la namma agent-ஐ **production-grade resilient** ஆக்கினோம் — parallel tool execution, automatic retry, and timeout protection add பண்ணோம்.

1. **`tools/retry_utils.py`** create பண்ணோம் — reusable utilities:
   - `with_retry()` decorator — exponential backoff-oடா (1s → 2s → 4s) automatic retry
   - `with_timeout()` helper — coroutine-ஐ குறிப்பிட்ட நேரத்துக்குள் complete pண்ணலைனா cancel பண்ணி clear error
2. **`agent/agent_core.py`** update பண்ணோம்:
   - `call_ollama()` — retry (3 attempts) + timeout (60s) protection add பண்ணோம்
   - `execute_single_tool_call()` — புதுசா function, ஒவ்வொரு tool call-க்கும் retry (2 attempts) + timeout (15s) protection
   - **Parallel execution** — LLM multiple tool calls kேட்டா, `asyncio.gather()` vaзhi **ஒரே நேரத்தில்** (sequential-ah இல்ல) execute பண்ணும்படி மாத்தினோம்
   - `return_exceptions=True` — ஒரு tool call fail aагினாலும், மற்ற calls-ஐ affect பண்ணாது
3. **Python packaging fix** — `agent/` and `tools/` folders-ஐ proper packages ஆக்க `__init__.py` files add பண்ணி, `python -m agent.agent_core` nு (module-style) run பண்ண venும் nு establish பண்ணோம்
4. Live test பண்ணோம் — LLM ஒரே message-ல **rண்டு வேறு tools** (`read_file` + `run_query`) kேட்டது, namma agent rண்டையும் **parallel-ஆ** execute பண்ணி, correctly combined final answer kொடுத்தது

**Concept Recap (Analogy):** Munadி namma "waiter" ஒரு dish முடிஞ்ச apparம் dhaan அடுத்த dish order pண்ணுவான் (sequential). Ippo rண்டு chefs (parallel execution) ஒரே நேரத்தில் rண்டு dishes cook பண்ணுவாங்க — waiter fast-ah serve பண்ணுவான். Retry = "kitchen busy nа konjum wait pண்ணி மறுபடியும் kேட்குwathு". Timeout = "romba நேரம் edutha, cancel பண்ணிடு, alternative யோசி".

---

## 2. Errors Faced & How We Solved Them

### Error 1: `ModuleNotFoundError: No module named 'tools'`

**Full Error:**
```
File "D:\project\mcp-tool-calling-agent\agent\agent_core.py", line 12, in <module>
    from tools.retry_utils import with_retry, with_timeout
ModuleNotFoundError: No module named 'tools'
```

**Root Cause:**
`python agent\agent_core.py` nு **direct file path** kொடுத்து run பண்ணும்போது, Python `agent/` folder-ஐ மட்டும் `sys.path`-ல add பண்ணுthу — **project root** (adhுல dhaan `tools/` folder இருக்கும்) sys.path-ல சேராது. Adhுனா `from tools.retry_utils import ...` line-ல Python "tools" nு எங்கேயும் தேட முடியாது.

**Analogy:** Neenga "agent" room-ல நிக்கிறீங்க, "tools" room-ல இருக்கும் ஒரு item வேணும் nு கேட்கிறீங்க — aana "tools" room door திறக்கவே இல்ல. Adhுனா item kாணல் nு solрான்.

**Fix:**
1. `agent/` and `tools/` folders-ஐ proper Python packages ஆக்க empty `__init__.py` files add பண்ணோம்:
   ```cmd
   type nul > agent\__init__.py
   type nul > tools\__init__.py
   ```
2. File-ஐ **module-style** run பண்ணோம் (project root-ல நிக்கும்போது):
   ```cmd
   python -m agent.agent_core
   ```
   (Note: `agent.agent_core` — dot notation, `.py` extension இல்லாம், backslash இல்லாம்.)

**📌 Future Reference:** Internal package imports irukura ஒவ்வொரு file-ஐயும் (`agent/`, `tools/`, `servers/`, `client/` — future-ல edhாவது ஒண்ணு இன்னொண்ணை import பண்ணா) **eppovum `python -m folder.file` nு dhaan run பண்ணனும்** — idhு namma project convention-ல already establish பண்ணின rule (Phase 1-லேயே note பண்ணிருந்தோம்), idhே error அதை concrete-ah confirm பண்ணுthу.

---

## 3. Final Working Code

### `tools/retry_utils.py`

```python
"""
Retry and Timeout Utilities - Reusable helpers for making tool calls
resilient to transient failures and hangs.
Phase 6: Exponential backoff retry + asyncio timeout wrapping.
"""

import asyncio
import functools


def with_retry(max_attempts: int = 3, base_delay: float = 1.0):
    """
    Decorator that retries an async function on failure, with exponential
    backoff (1s, 2s, 4s, ...) between attempts.

    Args:
        max_attempts: Total number of attempts before giving up.
        base_delay: Initial delay in seconds; doubles after each failed attempt.
    """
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
                        print(f"[Retry] Attempt {attempt} failed ({type(e).__name__}: {e}). "
                              f"Retrying in {delay:.1f}s...")
                        await asyncio.sleep(delay)
                    else:
                        print(f"[Retry] All {max_attempts} attempts failed.")

            raise last_exception

        return wrapper
    return decorator


async def with_timeout(coro, timeout_seconds: float, operation_name: str = "operation"):
    """
    Runs a coroutine with a timeout. Raises TimeoutError with a clear
    message if it takes too long.
    """
    try:
        return await asyncio.wait_for(coro, timeout=timeout_seconds)
    except asyncio.TimeoutError:
        raise TimeoutError(
            f"'{operation_name}' timed out after {timeout_seconds}s"
        )
```

### `agent/agent_core.py` (Parallel + Retry + Timeout Version)

```python
"""
Agent Core - Connects a local LLM (via Ollama) to MULTIPLE MCP servers.
Phase 6: Added parallel tool execution, retry logic, and timeout protection.
"""

import asyncio
import json
import httpx
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from tools.retry_utils import with_retry, with_timeout

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5"

TOOL_CALL_TIMEOUT_SECONDS = 15.0
OLLAMA_CALL_TIMEOUT_SECONDS = 60.0

SERVER_CONFIGS = {
    "file-server": StdioServerParameters(command="python", args=["servers/file_server.py"]),
    "github-server": StdioServerParameters(command="python", args=["servers/github_server.py"]),
    "sql-server": StdioServerParameters(command="python", args=["servers/sql_server.py"]),
    "python-server": StdioServerParameters(command="python", args=["servers/python_server.py"]),
}


def convert_mcp_tools_to_ollama_format(mcp_tools):
    ollama_tools = []
    for tool in mcp_tools:
        ollama_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.input_schema,
            }
        })
    return ollama_tools


@with_retry(max_attempts=3, base_delay=1.0)
async def call_ollama(messages, tools):
    """Calls Ollama with retry (network glitches) and timeout (hangs) protection."""
    payload = {"model": OLLAMA_MODEL, "messages": messages, "tools": tools, "stream": False}

    async def _do_call():
        async with httpx.AsyncClient(timeout=120.0) as http_client:
            response = await http_client.post(OLLAMA_URL, json=payload)
            response.raise_for_status()
            return response.json()

    return await with_timeout(_do_call(), OLLAMA_CALL_TIMEOUT_SECONDS, "Ollama chat call")


async def connect_all_servers(exit_stack: AsyncExitStack):
    sessions = {}
    tool_to_server = {}
    all_tools = []

    for server_name, params in SERVER_CONFIGS.items():
        read_stream, write_stream = await exit_stack.enter_async_context(stdio_client(params))
        session = await exit_stack.enter_async_context(ClientSession(read_stream, write_stream))
        await session.initialize()

        sessions[server_name] = session

        tools_response = await session.list_tools()
        for tool in tools_response.tools:
            tool_to_server[tool.name] = server_name
        all_tools.extend(tools_response.tools)

        print(f"[Connected to {server_name} - {len(tools_response.tools)} tool(s)]")

    ollama_tools = convert_mcp_tools_to_ollama_format(all_tools)
    return sessions, tool_to_server, ollama_tools


@with_retry(max_attempts=2, base_delay=1.0)
async def execute_single_tool_call(session, tool_name, tool_input, server_name):
    """
    Executes ONE tool call with timeout + retry protection.
    Used as a building block for parallel execution.
    """
    async def _do_call():
        return await session.call_tool(tool_name, arguments=tool_input)

    tool_result = await with_timeout(
        _do_call(), TOOL_CALL_TIMEOUT_SECONDS, f"tool call '{tool_name}' on {server_name}"
    )

    result_text = ""
    for content_block in tool_result.content:
        if content_block.type == "text":
            result_text += content_block.text

    return result_text


async def run_agent(user_message: str):
    async with AsyncExitStack() as exit_stack:
        sessions, tool_to_server, ollama_tools = await connect_all_servers(exit_stack)
        print()

        messages = [{"role": "user", "content": user_message}]
        print(f"User: {user_message}\n")

        result = await call_ollama(messages, ollama_tools)
        assistant_message = result["message"]
        tool_calls = assistant_message.get("tool_calls")

        if tool_calls:
            messages.append(assistant_message)

            # Step 1: Build a list of coroutines for ALL tool calls
            # (this is what enables PARALLEL execution)
            call_tasks = []
            call_metadata = []

            for tool_call in tool_calls:
                tool_name = tool_call["function"]["name"]
                tool_input = tool_call["function"]["arguments"]
                if isinstance(tool_input, str):
                    tool_input = json.loads(tool_input)

                server_name = tool_to_server.get(tool_name)
                if not server_name:
                    call_tasks.append(asyncio.sleep(0, result=f"Error: No server found for tool '{tool_name}'"))
                else:
                    print(f"[Queuing tool call: {tool_name} (on {server_name})] params={tool_input}")
                    session = sessions[server_name]
                    call_tasks.append(execute_single_tool_call(session, tool_name, tool_input, server_name))

                call_metadata.append(tool_name)

            print(f"\n[Executing {len(call_tasks)} tool call(s) in parallel...]\n")

            # Step 2: Run ALL tool calls concurrently, collecting results
            # (and errors, without one failure crashing the others)
            results = await asyncio.gather(*call_tasks, return_exceptions=True)

            # Step 3: Process results, add each back to the conversation
            for tool_name, result_text in zip(call_metadata, results):
                if isinstance(result_text, Exception):
                    result_text = f"Error: Tool '{tool_name}' failed - {type(result_text).__name__}: {result_text}"

                print(f"[Result for {tool_name}]: {result_text}\n")
                messages.append({"role": "tool", "content": result_text})

            final_result = await call_ollama(messages, ollama_tools)
            print(f"Agent: {final_result['message']['content']}")

        else:
            print(f"Agent: {assistant_message['content']}")


if __name__ == "__main__":
    asyncio.run(run_agent(
        "Read the contents of test.txt, and also tell me how many employees are in the database."
    ))
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Create retry utils file
type nul > tools\retry_utils.py
notepad tools\retry_utils.py

:: Make agent and tools proper Python packages
type nul > agent\__init__.py
type nul > tools\__init__.py

:: Syntax check
python -m py_compile tools\retry_utils.py
python -m py_compile agent\agent_core.py

:: Run as a MODULE (not direct file path) - required because of internal imports
python -m agent.agent_core
```

⚠️ **Idhுக்கு apparம் ella runs-ஐயும் இப்படி dhaan pண்ணனும்:**
```cmd
python -m agent.agent_core
```
**Idhு NOT:**
```cmd
python agent\agent_core.py    ❌ ModuleNotFoundError varும்
```

---

## 5. Verified Output

```
[Connected to file-server - 1 tool(s)]
[Connected to github-server - 2 tool(s)]
[Connected to sql-server - 1 tool(s)]
[Connected to python-server - 1 tool(s)]

User: Read the contents of test.txt, and also tell me how many employees are in the database.

[Queuing tool call: read_file (on file-server)] params={'file_path': 'test.txt'}
[Queuing tool call: run_query (on sql-server)] params={'sql_query': 'SELECT COUNT(*) FROM employees;'}

[Executing 2 tool call(s) in parallel...]

[Result for read_file]: Hello MCP World

[Result for run_query]: COUNT(*)
3

Agent: The content of the file 'test.txt' is:
```
Hello MCP World
```

According to the query result, there are 3 employees in the database.
```

✅ Confirmed: LLM requested 2 different tools in one turn (`read_file` + `run_query`), and the agent executed both **concurrently** (not sequentially) via `asyncio.gather()`, then correctly combined both results into one final answer.

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **All internal-import files must run as modules** (`python -m folder.file`), never as direct file paths (`python folder\file.py`). This applies to `agent/`, `tools/`, and any future package that imports from another package in this project.
- ✅ **`with_retry()` and `with_timeout()` are now reusable** — future tools/servers (Phase 7+ auth calls, external APIs) can wrap their calls with these same decorators/helpers instead of writing retry logic from scratch each time.
- ✅ **`return_exceptions=True` in `asyncio.gather()`** — idhு critical decision: ஒரு tool call fail aагினாலும், மற்ற parallel calls **continue** pண்ணும், exception ஆக propagate ஆகி whole agent crash ஆகாது. Ovvoru result manually check பண்ணி (`isinstance(result_text, Exception)`), error-ஐ graceful-ah handle பண்ணுறோம்.
- ✅ **Exponential backoff (1s → 2s → 4s)** — idhு network retry-க்கு best practice, fixed delay (e.g., எப்போதும் 1s) vida better — server load spike-ல fixed retries எல்லாம் ஒரே நேரத்தில் மறுபடியும் hit பண்ணி situation-ஐ மோசமாக்கலாம், exponential backoff idha தவிர்க்கும்.
- 📌 Timeout values (`TOOL_CALL_TIMEOUT_SECONDS = 15.0`, `OLLAMA_CALL_TIMEOUT_SECONDS = 60.0`) top-ல easy-ah configurable-ஆ vைச்சிருக்கோம் — future-ல heavy operations (e.g., big SQL queries, large file reads) வந்தா, per-tool timeout override பண்ண வாய்ப்பு (Phase 8+ enhancement-ஆ consider பண்ணலாம்).
- 📌 Retry attempts வேறு வேறு components-க்கு வேறு வேறு (`call_ollama`: 3 attempts, tool calls: 2 attempts) — LLM API call, network-தான் mostly fail aаанா retry worth pண்ணும்; tool calls சில நேரம் "logic error" (bad input) ஆக இருக்கலாம், adhுக்கு retry help பண்ணாது, adhுனா குறைவான attempts.

---

## 7. Next Phase

**Phase 7:** Authentication/Authorization + API keys/OAuth + Secret Manager build பண்ணுவோம் — ippo namma tools "yaаரும் kேட்டா execute" pண்ணுது (no access control). Phase 7-ல user identity verify பண்ணி, role-based permissions (e.g., "இந்த user SQL INSERT பண்ண permission இல்ல") add பண்ணி, secrets (API keys, tokens) proper-ah manage பண்ணும் system build பண்ணுவோம்.
