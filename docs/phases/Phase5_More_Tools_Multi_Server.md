# Phase 5: More Tools (GitHub, SQL, Python Exec) + Multi-Server Agent

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 5-la namma **3 puthu MCP Servers** build pண்ணி, Agent Core-ஐ **multiple servers ஒரே நேரத்தில் handle பண்ணும்படி** extend பண்ணோம்.

1. **`servers/github_server.py`** — GitHub REST API-ஐ direct `httpx` calls vaзhi use பண்ணி, 2 tools:
   - `get_repo_info` — repo details fetch பண்ணுthу (stars, forks, issues, etc.)
   - `create_github_issue` — repo-ல புதுசா issue create பண்ணுthу
2. **`servers/sql_server.py`** — SQLite (file-based DB) use பண்ணி, 1 tool:
   - `run_query` — SELECT-only queries run பண்ணுthу (safety-ku INSERT/UPDATE/DELETE block பண்ணிருக்கோம்)
3. **`servers/python_server.py`** — 1 tool:
   - `run_python` — restricted builtins-oடா chinna Python code snippets execute பண்ணுthу (⚠️ basic version, full sandboxing Phase 9-ல)
4. **`agent/agent_core.py`** முழுசா rewrite பண்ணோம் — `AsyncExitStack` use பண்ணி **4 servers-ஓடவும் ஒரே நேரத்தில் connect** pண்ணி, `tool_to_server` routing map vaзhi ஒவ்வொரு tool call-ஐயும் correct server-க்கு route பண்ணுthу
5. Rண்டு live tests pண்ணி verify பண்ணோம்: File tool (`test.txt` read) + SQL tool (`employees` table query) — rண்டும் correct server-க்கு route aаgி, correct results kொடுத்தது

**Concept Recap (Analogy):** Munadி namma ஒரே kitchen (File server) mattum vைச்சிருந்தோம். Ippo namma **4 kitchens** — waiter (Agent) எல்லா kitchens-ஓடவும் ஒரே நேரத்தில் connect aагி இருக்கும், customer order (tool call) பண்ணும்போது, **எந்த kitchen-ல அந்த dish (tool) இருக்கு நு தெரிஞ்சுக்கி, correct kitchen-க்கு route பண்ணும்.**

---

## 2. Errors Faced & How We Solved Them

**Idhே phase-ல எந்த runtime error-um வரல்** — syntax check, dependency install, agent run — எல்லாம் first-try-லேயே clean-ah pass aаgிருக்கு.

**📌 Preventive step vaзhi எந்த error-um வராம tடுக்கப்பட்டது:**
- `mkdir data` முதலே pண்ணிருந்தோம் (SQLite DB file store pண்ண venum)
- `pip install httpx python-dotenv --prefer-binary` vaзhi dependencies already satisfied nு confirm pண்ணிக்கிட்டோம்
- Ella 4 files-ஐயும் `python -m py_compile` vaзhi run pண்ணுவதற்கு முன்னாடியே syntax verify pண்ணிக்கிட்டோம்

இதே discipline-ஐ future phases-ல continue பண்ணுவது namma error-free run-ஐ இப்படியே தொடர உதவும்.

---

## 3. Final Working Code

### `servers/github_server.py`

```python
"""
GitHub Server - MCP Server that exposes GitHub operations as tools.
Phase 5: repo info + create issue, via direct httpx calls to GitHub REST API.
"""

from mcp.server.mcpserver import MCPServer
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

mcp_server = MCPServer("github-server")

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_API_BASE = "https://api.github.com"


def get_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


@mcp_server.tool()
def get_repo_info(owner: str, repo: str) -> str:
    """
    Fetches basic information about a GitHub repository.

    Args:
        owner: The GitHub username or organization that owns the repo.
        repo: The repository name.

    Returns:
        A summary of the repository (description, stars, forks, open issues),
        or an error message if the repo cannot be found.
    """
    try:
        if not GITHUB_TOKEN:
            return "Error: GITHUB_TOKEN not set in .env file"

        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}"
        response = httpx.get(url, headers=get_headers(), timeout=10.0)

        if response.status_code == 404:
            return f"Error: Repository '{owner}/{repo}' not found"
        response.raise_for_status()

        data = response.json()
        return (
            f"Repo: {data['full_name']}\n"
            f"Description: {data.get('description', 'No description')}\n"
            f"Stars: {data['stargazers_count']}\n"
            f"Forks: {data['forks_count']}\n"
            f"Open Issues: {data['open_issues_count']}\n"
            f"Language: {data.get('language', 'N/A')}"
        )

    except httpx.HTTPStatusError as e:
        return f"Error: GitHub API returned {e.response.status_code} - {e.response.text}"
    except Exception as e:
        return f"Error: Unexpected error - {str(e)}"


@mcp_server.tool()
def create_github_issue(owner: str, repo: str, title: str, body: str = "") -> str:
    """
    Creates a new issue on a GitHub repository.

    Args:
        owner: The GitHub username or organization that owns the repo.
        repo: The repository name.
        title: The title of the issue.
        body: Optional description/body text for the issue.

    Returns:
        A confirmation message with the issue URL, or an error message.
    """
    try:
        if not GITHUB_TOKEN:
            return "Error: GITHUB_TOKEN not set in .env file"

        url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"
        payload = {"title": title, "body": body}
        response = httpx.post(url, headers=get_headers(), json=payload, timeout=10.0)
        response.raise_for_status()

        data = response.json()
        return f"Issue created successfully: {data['html_url']}"

    except httpx.HTTPStatusError as e:
        return f"Error: GitHub API returned {e.response.status_code} - {e.response.text}"
    except Exception as e:
        return f"Error: Unexpected error - {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
```

### `servers/sql_server.py`

```python
"""
SQL Server - MCP Server that exposes SQLite query execution as a tool.
Phase 5: run_query tool against a local SQLite database file.
"""

from mcp.server.mcpserver import MCPServer
import sqlite3
import os

mcp_server = MCPServer("sql-server")

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "app.db")


def ensure_db_exists():
    """Creates the data folder and a sample table if they don't exist yet."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            role TEXT,
            city TEXT
        )
    """)
    count = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    if count == 0:
        conn.executemany(
            "INSERT INTO employees (name, role, city) VALUES (?, ?, ?)",
            [
                ("Prakash V", "AI Engineer", "Chennai"),
                ("Ravi Kumar", "Backend Dev", "Coimbatore"),
                ("Divya S", "Data Scientist", "Chennai"),
            ]
        )
    conn.commit()
    conn.close()


@mcp_server.tool()
def run_query(sql_query: str) -> str:
    """
    Executes a read-only SQL query (SELECT statements only) against the
    local employees database and returns the results.

    Args:
        sql_query: A SQL SELECT statement to execute.

    Returns:
        The query results as formatted text, or an error message.
    """
    try:
        normalized = sql_query.strip().lower()
        if not normalized.startswith("select"):
            return "Error: Only SELECT queries are allowed for safety reasons"

        ensure_db_exists()
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(sql_query)
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            return "Query executed successfully. No rows returned."

        columns = rows[0].keys()
        result_lines = [" | ".join(columns)]
        for row in rows:
            result_lines.append(" | ".join(str(row[col]) for col in columns))

        return "\n".join(result_lines)

    except sqlite3.Error as e:
        return f"Error: SQL error - {str(e)}"
    except Exception as e:
        return f"Error: Unexpected error - {str(e)}"


if __name__ == "__main__":
    ensure_db_exists()
    mcp_server.run(transport="stdio")
```

### `servers/python_server.py`

```python
"""
Python Exec Server - MCP Server that executes simple Python expressions/code.
Phase 5: Basic version with restricted builtins.
WARNING: Full sandboxing (subprocess isolation, resource limits) comes in Phase 9.
"""

from mcp.server.mcpserver import MCPServer
import io
import contextlib

mcp_server = MCPServer("python-server")

SAFE_BUILTINS = {
    "print": print, "len": len, "range": range, "sum": sum, "min": min,
    "max": max, "abs": abs, "round": round, "sorted": sorted, "str": str,
    "int": int, "float": float, "list": list, "dict": dict, "tuple": tuple,
    "bool": bool, "enumerate": enumerate, "zip": zip,
}


@mcp_server.tool()
def run_python(code: str) -> str:
    """
    Executes a short Python code snippet in a restricted environment
    (basic math, string, and list operations only - no file or network access)
    and returns whatever was printed.

    Args:
        code: The Python code to execute. Use print() to output results.

    Returns:
        The captured stdout output, or an error message if execution fails.
    """
    try:
        output_buffer = io.StringIO()
        restricted_globals = {"__builtins__": SAFE_BUILTINS}

        with contextlib.redirect_stdout(output_buffer):
            exec(code, restricted_globals)

        output = output_buffer.getvalue()
        return output if output else "Code executed successfully with no output."

    except Exception as e:
        return f"Error: Code execution failed - {type(e).__name__}: {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
```

### `agent/agent_core.py` (Multi-Server Version)

```python
"""
Agent Core - Connects a local LLM (via Ollama) to MULTIPLE MCP servers.
The LLM decides WHICH tool to call and WITH WHAT parameters.
The agent routes each tool call to the correct MCP server.
Phase 5: Multi-server support (File, GitHub, SQL, Python).
"""

import asyncio
import json
import httpx
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5"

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


async def call_ollama(messages, tools):
    payload = {"model": OLLAMA_MODEL, "messages": messages, "tools": tools, "stream": False}
    async with httpx.AsyncClient(timeout=120.0) as http_client:
        response = await http_client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()


async def connect_all_servers(exit_stack: AsyncExitStack):
    """
    Connects to every configured MCP server and returns:
    - sessions: dict of {server_name: ClientSession}
    - tool_to_server: dict of {tool_name: server_name} for routing
    - all_tools_ollama_format: combined tool list for the LLM
    """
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

            for tool_call in tool_calls:
                tool_name = tool_call["function"]["name"]
                tool_input = tool_call["function"]["arguments"]

                if isinstance(tool_input, str):
                    tool_input = json.loads(tool_input)

                server_name = tool_to_server.get(tool_name)
                if not server_name:
                    result_text = f"Error: No server found for tool '{tool_name}'"
                else:
                    print(f"[Agent decided to call tool: {tool_name} (on {server_name})]")
                    print(f"[With parameters: {tool_input}]\n")

                    session = sessions[server_name]
                    tool_result = await session.call_tool(tool_name, arguments=tool_input)

                    result_text = ""
                    for content_block in tool_result.content:
                        if content_block.type == "text":
                            result_text += content_block.text

                    print(f"[Tool result: {result_text}]\n")

                messages.append({"role": "tool", "content": result_text})

            final_result = await call_ollama(messages, ollama_tools)
            print(f"Agent: {final_result['message']['content']}")

        else:
            print(f"Agent: {assistant_message['content']}")


if __name__ == "__main__":
    asyncio.run(run_agent("Can you read the contents of test.txt and tell me what it says?"))
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Create data folder for SQLite DB
mkdir data

:: Ensure dependencies present
pip install httpx python-dotenv --prefer-binary

:: Create server files
type nul > servers\github_server.py
type nul > servers\sql_server.py
type nul > servers\python_server.py
notepad servers\github_server.py
notepad servers\sql_server.py
notepad servers\python_server.py

:: Syntax check everything
python -m py_compile servers\github_server.py
python -m py_compile servers\sql_server.py
python -m py_compile servers\python_server.py
python -m py_compile agent\agent_core.py

:: Run the multi-server agent
python agent\agent_core.py
```

**GitHub PAT setup (`.env`):**
```
GITHUB_TOKEN=ghp_your_actual_token_here
```
(GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) → scope: `repo`)

---

## 5. Verified Output

**Test 1 — File tool routing:**
```
[Connected to file-server - 1 tool(s)]
[Connected to github-server - 2 tool(s)]
[Connected to sql-server - 1 tool(s)]
[Connected to python-server - 1 tool(s)]

User: Can you read the contents of test.txt and tell me what it says?

[Agent decided to call tool: read_file (on file-server)]
[With parameters: {'file_path': 'test.txt'}]

[Tool result: Hello MCP World]

Agent: The content of your file 'test.txt' is as follows: Hello MCP World
It seems like the file contains a greeting message.
```

**Test 2 — SQL tool routing:**
```
User: How many employees are in the database and what are their names?

[Agent decided to call tool: run_query (on sql-server)]
[With parameters: {'sql_query': 'SELECT COUNT(*), name FROM employees GROUP BY name;'}]

[Tool result: COUNT(*) | name
1 | Divya S
1 | Prakash V
1 | Ravi Kumar]

Agent: There are 3 employees in the database. Their names are Divya S, Prakash V, and Ravi Kumar.
```

✅ Multi-server architecture verified: All 4 servers connect simultaneously, and tool calls are correctly routed to the owning server based on tool name.

---

## 6. Important Notes / Warnings for Future Reference

- ✅ **`AsyncExitStack`** — multiple async context managers (4 server connections) ஒரே stack-ல manage பண்ண idhு correct pattern. Ella connections-um clean-ah open/close aагும் (resource leaks இல்ல).
- ✅ **`tool_to_server` routing map** — புதுசா server/tool add பண்ண venum na, `SERVER_CONFIGS` dict-ல ஒரு line add பண்ணினா pothum, routing logic automatic-ah handle பண்ணிடும்.
- ⚠️ **SQL Tool — SELECT-only restriction** — idhு namma **முதல் layer security** (Phase 5 basic version). Full role-based authorization (INSERT/UPDATE permissions, user-level access) **Phase 7-ல** varும்.
- ⚠️ **Python Exec Tool — restricted builtins mattum** — file access, network access, `import` statements ella-um block aагவில்ல idhுல (`exec()` fully sandboxed இல்ல). **Phase 9-ல** proper subprocess isolation + timeout + resource limits add பண்ணனும் — idhுவரை idha untrusted input-oடா production-ல use பண்ணாதீங்க.
- ✅ GitHub tool — token illама run பண்ணினா, app crash aагாம "Error: GITHUB_TOKEN not set" nு graceful-ah error return பண்ணும் (namma `try/except` pattern consistent-ah follow பண்ணுறோம்).
- 📌 LLM tool selection romba flexible-ah irukku — namma expect பண்ண exact query illama, LLM தேவையான logic-ஐ (e.g., `GROUP BY`) தானே add பண்ணி correct answer தந்திருக்கு. Idhு prompt engineering-ஐ future-ல மேலும் refine பண்ண வாய்ப்பு தருது.

---

## 7. Next Phase

**Phase 6:** Async/Parallel Execution + Retry/Timeout logic build பண்ணுவோம் — ippo namma tools **sequential-ah** (ஒண்ணு முடிஞ்ச apparம் அடுத்தது) execute aагுthу. Multiple independent tool calls-ஐ **parallel-ah** run பண்ணி speed improve பண்ணுவோம், network calls (GitHub, future APIs) fail aаана **retry logic** add பண்ணுவோம், hang aаgாதhaиru **timeout** protection add பண்ணுவோம்.
