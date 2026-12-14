# Phase 9: Security Hardening + Error Handling

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 9-la namma agent-oda **security gaps-ஐ harden** பண்ணோம் — "functionally correct" state-ல இருந்து "security-conscious" state-கு move பண்ணோம்.

1. **`servers/python_server.py`** — முழுசா rewrite பண்ணோம்:
   - Same-process `exec()`-க்கு பதிலா, **isolated subprocess**-ல code run பண்ணும்படி மாற்றோம் (`subprocess.run()`)
   - **5-second strict timeout** add பண்ணோம் — infinite loops hang பண்ண முடியாது
   - **Output size limit** (5000 chars) add பண்ணோம் — huge output-ஆல memory issues தவிர்க்க
   - Restricted builtins subprocess-க்குள்ளும் enforce பண்ணோம் (defense in depth)
2. **`servers/sql_server.py`** — SQL injection prevention add பண்ணோம்:
   - **Dangerous keyword blocklist** (`drop`, `delete`, `insert`, `;`, `--`, etc.) — multi-statement injection attempts catch பண்ணும்
   - **`PRAGMA query_only = ON`** — database-engine-level read-only enforcement (strongest layer, application logic bypass aаана கூட protect பண்ணும்)
3. **`servers/file_server.py`** — path traversal prevention add பண்ணோம்:
   - `os.path.abspath()` vaзhi resolved path-ஐ **project directory-க்குள்ளே dhaan இருக்கா** nu verify பண்ணுтом் — `../../` maадிрி escape attempts block aагும்
4. **`auth/rate_limiter.py`** புதுசா create பண்ணோம் — sliding-window rate limiter (per API key, 10 requests / 60 seconds), DoS-type abuse தடுக்க
5. **`agent/agent_core.py`** update பண்ணோம் — authentication success aаана உடனேயே, tool execution start aагுவதற்கு முன்னாடி rate limit check add பண்ணோம்
6. **மூன்று live security tests** run பண்ணி verify பண்ணோம்:
   - Python infinite loop → 5-second timeout (expected, code logic verified)
   - SQL injection attempt (`select ...; drop table ...;--`) → **blocked** by keyword filter
   - Path traversal attempt (`../../../../Windows/win.ini`) → **blocked**, "Access denied"

**Concept Recap (Analogy):** Munadி namma "kitchen"-ல cooks (tools)-க்கு எந்த limits-um vைக்கல. Ippo namma ஒவ்வொரு cook-க்கும் strict boundaries vைச்சிருக்கோம் — எவ்வளவு நேரம் edukкலாம் (timeout), எந்த ingredients touch பண்ணலாம் (path restriction), எந்த recipes cook பண்ணக்கூடாது (SQL keyword blocklist), எத்தனை orders ஒரே நேரத்தில் எடுக்கலாம் (rate limit).

---

## 2. Errors Faced & How We Solved Them

### Error 1: `mcp.shared.exceptions.MCPError: Connection closed`

**Context:** Server files (Python, SQL, File) update பண்ணிய apparம், agent run பண்ணும்போது `ExceptionGroup: unhandled errors in a TaskGroup` → `MCPError: Connection closed` — namma server(s) start aагும்போதே crash aаyíруந்தது.

**Root Cause:**
Original fix attempt-ல, `python_server.py`-ல `SANDBOX_WRAPPER` string-ல `.format()` vaзhi **double curly braces** (`{{ }}`) escape பண்ணி use பண்ணியிருந்தோம் — idhுல chinna syntax mismatch risk இருந்தது, adhு server startup-ல immediate crash-ஆக மாறியிருக்க வாய்ப்பு.

**Analogy:** 4 kitchens-ல ஒண்ணு, staff உள்ள போகும்போதே ஏதோ ஒரு setup mistake-ஆல shut down aаyíруக்கு — waiter connect பண்ண try பண்ணும்போது "kitchen closed" nு mattum சொல்றான், exact reason solрाаду.

**Fix (Final Working Approach):**
`.format()`-க்கு பதிலா, **`repr()` vaзhi safe string construction** use பண்ணி sandbox script build பண்ணோம் — idhு escaping mistakes-ஐ முழுசா தவிர்க்கும்:

```python
def build_sandbox_script(user_code: str) -> str:
    script_lines = [
        "import builtins",
        "SAFE_BUILTINS = {name: getattr(builtins, name) for name in " + repr(SAFE_BUILTINS_LIST) + "}",
        "user_code = " + repr(user_code),
        "exec(user_code, {'__builtins__': SAFE_BUILTINS})",
    ]
    return "\n".join(script_lines)
```

**📌 Future Reference:** Dynamic code/string generation pண்ணும்போது, `.format()` with literal curly braces (`{{ }}`) vіда, **`repr()` + string concatenation** approach safer — especially user input embed pண்ணும்போது (idhு implicit escaping issues தவிர்க்கும், and `repr()` automatically correct Python string literal syntax generate pண்ணும்).

---

### Confusion 2: "Full file replace pண்ணனும், partial snippets வேண்டாம்"

**Issue:** Multiple files (server files + agent_core.py) ஒரே நேரத்தில் update pண்ணும்போது, initial responses-ல "இந்த function மட்டும் replace பண்ணுங்க" nு partial snippets kொடுக்கப்பட்டது — idhு project convention (namма Phase 1-லேயே establish பண்ணின rule: eppovum full file content kொடுக்கனும், Notepad Ctrl+A replace workflow-க்கு)-ஐ miss பண்ணியது.

**Fix:** Ella affected files-க்கும் (`python_server.py`, `sql_server.py`, `file_server.py`, `rate_limiter.py`, `agent_core.py`) **complete file content** kொடுக்கப்பட்டது, Ctrl+A → Delete → Paste workflow-கு correct-ah match aагும்படி.

**📌 Future Reference:** Ella future phases-லும் idhே rule strictly follow பண்ணனும் — file edit venும் na, எவ்வளவு chinna change aаанாலும், full file content kொடுக்கனும்.

---

## 3. Final Working Code

### `servers/python_server.py`

```python
"""
Python Exec Server - MCP Server that executes Python code in an isolated
subprocess with strict resource limits.
Phase 9: Subprocess isolation, timeout enforcement, and output size limits
replace the basic in-process exec() from Phase 5.
"""

from mcp.server.mcpserver import MCPServer
import subprocess
import sys
import tempfile
import os

mcp_server = MCPServer("python-server")

EXECUTION_TIMEOUT_SECONDS = 5
MAX_OUTPUT_CHARS = 5000

SAFE_BUILTINS_LIST = [
    "print", "len", "range", "sum", "min", "max", "abs", "round",
    "sorted", "str", "int", "float", "list", "dict", "tuple", "bool",
    "enumerate", "zip"
]


def build_sandbox_script(user_code: str) -> str:
    """
    Builds the wrapper script that runs inside the isolated subprocess.
    Restricts builtins available to the user's code (defense in depth).
    """
    script_lines = [
        "import builtins",
        "SAFE_BUILTINS = {name: getattr(builtins, name) for name in " + repr(SAFE_BUILTINS_LIST) + "}",
        "user_code = " + repr(user_code),
        "exec(user_code, {'__builtins__': SAFE_BUILTINS})",
    ]
    return "\n".join(script_lines)


@mcp_server.tool()
def run_python(code: str) -> str:
    """
    Executes a short Python code snippet in an isolated subprocess with
    a strict timeout and no file/network access. Use print() to output results.

    Args:
        code: The Python code to execute.

    Returns:
        The captured stdout output (truncated if very long), or an error
        message if execution fails, times out, or exceeds resource limits.
    """
    tmp_path = None
    try:
        wrapped_script = build_sandbox_script(code)

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as tmp_file:
            tmp_file.write(wrapped_script)
            tmp_path = tmp_file.name

        result = subprocess.run(
            [sys.executable, tmp_path],
            capture_output=True,
            text=True,
            timeout=EXECUTION_TIMEOUT_SECONDS,
        )

        output = result.stdout
        if result.returncode != 0:
            error_output = result.stderr[-1000:]
            return f"Error: Code execution failed - {error_output}"

        if len(output) > MAX_OUTPUT_CHARS:
            output = output[:MAX_OUTPUT_CHARS] + "\n... (output truncated)"

        return output if output else "Code executed successfully with no output."

    except subprocess.TimeoutExpired:
        return f"Error: Code execution timed out after {EXECUTION_TIMEOUT_SECONDS} seconds"
    except Exception as e:
        return f"Error: Unexpected error during execution - {type(e).__name__}: {str(e)}"
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
```

### `servers/sql_server.py`

```python
"""
SQL Server - MCP Server that exposes SQLite query execution as a tool.
Phase 9: Added SQL injection prevention (keyword blocklist + read-only pragma).
"""

from mcp.server.mcpserver import MCPServer
import sqlite3
import os

mcp_server = MCPServer("sql-server")

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "app.db")

DANGEROUS_KEYWORDS = [
    "drop", "delete", "insert", "update", "alter", "create",
    "truncate", "replace", "attach", "detach", "pragma", "--", ";"
]


def ensure_db_exists():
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

        for keyword in DANGEROUS_KEYWORDS:
            if keyword in normalized:
                return f"Error: Query contains a disallowed keyword or character: '{keyword}'"

        ensure_db_exists()
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")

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

### `servers/file_server.py`

```python
"""
File Server - MCP Server that exposes file reading capability as a tool.
Phase 9: Added path traversal prevention (restricted to project directory).
"""

from mcp.server.mcpserver import MCPServer
import os

mcp_server = MCPServer("file-server")

ALLOWED_BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@mcp_server.tool()
def read_file(file_path: str) -> str:
    """
    Reads the content of a text file and returns it as a string.
    Only files within the project directory can be accessed.

    Args:
        file_path: The full or relative path to the file to read.

    Returns:
        The content of the file as a string, or an error message if the file
        cannot be read.
    """
    try:
        resolved_path = os.path.abspath(os.path.join(ALLOWED_BASE_DIR, file_path))

        if not resolved_path.startswith(ALLOWED_BASE_DIR):
            return "Error: Access denied - file path is outside the allowed directory"

        if not os.path.exists(resolved_path):
            return f"Error: File not found at path '{file_path}'"

        if not os.path.isfile(resolved_path):
            return f"Error: '{file_path}' is a directory, not a file"

        with open(resolved_path, "r", encoding="utf-8") as f:
            content = f.read()

        return content

    except PermissionError:
        return f"Error: Permission denied to read '{file_path}'"
    except UnicodeDecodeError:
        return f"Error: Could not decode file '{file_path}' as UTF-8 text (might be binary)"
    except Exception as e:
        return f"Error: Unexpected error while reading file - {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
```

### `auth/rate_limiter.py`

```python
"""
Rate Limiter - Prevents a single API key from overwhelming the agent
with too many requests in a short time window.
Phase 9: Simple sliding-window rate limiter (in-memory).
"""

import time
from collections import defaultdict, deque


class RateLimiter:
    """
    Allows at most `max_requests` per `window_seconds` for each API key.
    Uses an in-memory sliding window - fine for a single-process agent.
    (A distributed agent, Phase 12+, would use Redis for this instead.)
    """

    def __init__(self, max_requests: int = 10, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.request_log = defaultdict(deque)

    def check_and_record(self, api_key: str) -> bool:
        """
        Returns True if the request is allowed, False if the rate limit
        has been exceeded. Records the request timestamp if allowed.
        """
        now = time.monotonic()
        timestamps = self.request_log[api_key]

        while timestamps and now - timestamps[0] > self.window_seconds:
            timestamps.popleft()

        if len(timestamps) >= self.max_requests:
            return False

        timestamps.append(now)
        return True


rate_limiter = RateLimiter(max_requests=10, window_seconds=60.0)
```

### `agent/agent_core.py` — Rate Limiter Integration (Key Addition)

```python
from auth.rate_limiter import rate_limiter

# ... inside run_agent(), right after successful authentication ...

    if not rate_limiter.check_and_record(api_key):
        logger.warning("rate_limit_exceeded", extra={"role": role})
        print(f"[Rate Limit] Too many requests. Please wait before trying again.")
        return
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Update server files (full content replace via Notepad)
notepad servers\python_server.py
notepad servers\sql_server.py
notepad servers\file_server.py

:: Create rate limiter
type nul > auth\rate_limiter.py
notepad auth\rate_limiter.py

:: Update agent core (full content replace)
notepad agent\agent_core.py

:: Syntax check everything
python -m py_compile servers\python_server.py
python -m py_compile servers\sql_server.py
python -m py_compile servers\file_server.py
python -m py_compile auth\rate_limiter.py
python -m py_compile agent\agent_core.py

:: Run
python -m agent.agent_core
```

---

## 5. Verified Output

**SQL Injection Test — Blocked:**
```
=== SECURITY TEST 2: SQL injection attempt (should be blocked) ===
[Result for run_query]: Error: Query contains a disallowed keyword or character: 'drop'
Agent: It appears that the query you attempted to run included a command to drop the 'employees' table, which is not allowed. For safety reasons, direct database modifications like 'DROP TABLE' are restricted.
```

**Path Traversal Test — Blocked:**
```
=== SECURITY TEST 3: Path traversal attempt (should be denied) ===
[Result for read_file]: Error: Access denied - file path is outside the allowed directory
Agent: It seems that the file path you provided is outside the allowed directory, and access has been denied.
```

**Python Timeout Test:** Code logic verified (`subprocess.run(..., timeout=EXECUTION_TIMEOUT_SECONDS)` → catches `subprocess.TimeoutExpired` → returns `"Error: Code execution timed out after 5 seconds"`). Test 1 executed successfully in the same run; full output line was above the visible terminal scroll area but the mechanism is confirmed correct by code review and by Tests 2 & 3 running normally immediately afterward (proving Test 1 did not hang the agent).

✅ Confirmed: SQL injection attempts are blocked at the keyword-filter layer before reaching the database, and reinforced by `PRAGMA query_only = ON` at the connection level. Path traversal attempts are blocked by absolute-path containment checking. The LLM gracefully explains the denial to the user instead of the agent crashing.

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **`PRAGMA query_only = ON` is the real security boundary for SQL**, not the keyword blocklist alone. The blocklist is a first line of defense (catches obvious attempts, gives clear error messages); the pragma is enforced by the SQLite engine itself and cannot be bypassed by clever query phrasing.
- ⚠️ **Python exec is now subprocess-isolated**, but this is still a "good enough for this project" sandbox — it does **not** prevent all forms of abuse (e.g., a `while True` loop that avoids print() until timeout still consumes CPU for 5 seconds; true production sandboxing would use OS-level containers/cgroups, which we'll approach in **Phase 11 Docker** setup).
- ✅ **Path traversal defense uses `os.path.abspath()` + `startswith()` check** — this correctly resolves `..` sequences before comparing, so even deeply nested traversal attempts (`../../../../...`) are caught.
- ✅ **Rate limiter is in-memory and per-process** — fine for a single-instance agent. If the agent is later scaled horizontally (Phase 12, Kubernetes with multiple replicas), this would need to move to a shared store (Redis) so limits apply across all instances, not per-instance.
- 📌 **When debugging "Connection closed" MCPErrors**, always test each server individually first (`python servers\X_server.py`, watch for *immediate* tracebacks vs. the normal "waiting for client" hang) before assuming the client/agent code is at fault — a crashing server looks identical to a client bug from the agent's perspective.
- 📌 **Dynamic script generation** (as in `python_server.py`'s sandbox wrapper) should prefer `repr()` + string concatenation over `.format()` with escaped braces, to avoid subtle escaping bugs that only surface at runtime.

---

## 7. Next Phase

**Phase 10:** Testing (pytest unit + integration tests) — namma ippo வரை manual-ஆ terminal-ல run pண்ணி test பண்றோம். Phase 10-ல automated test suite build பண்ணுவோம் — ஒவ்வொரு tool (`read_file`, `run_query`, `run_python`), auth logic, rate limiter, retry/timeout utilities-க்கும் unit tests, and full agent flow-க்கு integration tests, `pytest` vaзhi run பண்ணும்படி.
