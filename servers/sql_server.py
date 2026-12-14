"""
SQL Server (Day 3 Hardened).

Read-only SQLite MCP server. Database initialization lives in scripts/seed_demo.py.
Enforces read-only URI connection, PRAGMA query_only, sqlite3.set_authorizer,
progress_handler execution timeout, CTE-friendly SELECT validation, and row limits.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

load_dotenv()

mcp_server = MCPServer("sql-server")

DEFAULT_DATA_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "demo_data"))

ALLOWED_AUTHORIZER_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
}
# SQLITE_RECURSIVE may exist depending on Python's sqlite3 version (CTE support)
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    ALLOWED_AUTHORIZER_ACTIONS.add(sqlite3.SQLITE_RECURSIVE)

SAFE_READ_FUNCTIONS = {
    "abs", "avg", "coalesce", "count", "date", "datetime", "ifnull",
    "instr", "length", "lower", "ltrim", "max", "min", "nullif",
    "printf", "round", "rtrim", "strftime", "substr", "substring",
    "sum", "total", "trim", "typeof", "upper",
}


def get_db_path() -> str:
    explicit = os.getenv("SQL_DB_PATH")
    if explicit:
        return os.path.realpath(os.path.abspath(explicit))
    data_root = os.getenv("TOOL_DATA_ROOT") or DEFAULT_DATA_ROOT
    return os.path.realpath(os.path.join(os.path.abspath(data_root), "metrics.db"))


def get_max_rows() -> int:
    return int(os.getenv("SQL_MAX_ROWS", "200"))


def get_timeout_ms() -> int:
    return int(os.getenv("SQL_TIMEOUT_MS", "2000"))


def _strip_leading_comments(sql: str) -> str:
    text = sql.strip()
    while True:
        if text.startswith("--"):
            nl = text.find("\n")
            if nl == -1:
                return ""
            text = text[nl + 1 :].lstrip()
        elif text.startswith("/*"):
            end = text.find("*/")
            if end == -1:
                return text
            text = text[end + 2 :].lstrip()
        else:
            break
    return text


def _has_multiple_statements(sql: str) -> bool:
    """Checks for semicolons outside single-quoted string literals."""
    trimmed = sql.strip()
    if trimmed.endswith(";"):
        trimmed = trimmed[:-1].strip()
    in_single_quote = False
    i = 0
    while i < len(trimmed):
        ch = trimmed[i]
        if ch == "'":
            if i + 1 < len(trimmed) and trimmed[i + 1] == "'":
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == ";" and not in_single_quote:
            return True
        i += 1
    return False


def _read_only_authorizer(action: int, arg1: str | None, arg2: str | None, db_name: str | None, source: str | None) -> int:
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        if db_name and db_name != "main":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION:
        if arg2 and arg2.lower() in SAFE_READ_FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if hasattr(sqlite3, "SQLITE_RECURSIVE") and action == sqlite3.SQLITE_RECURSIVE:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _open_readonly_connection(db_path: str) -> sqlite3.Connection:
    uri = Path(db_path).as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


@mcp_server.tool()
def get_schema() -> str:
    """查看 SQLite 数据库的表结构、列名、字段类型与行数（Schema inspection）。Returns table names, column definitions, and row counts."""
    db_path = get_db_path()
    if not os.path.exists(db_path):
        return f"Error: Database file not found at '{db_path}'. Run scripts/seed_demo.py first."

    conn: sqlite3.Connection | None = None
    try:
        conn = _open_readonly_connection(db_path)
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        if not tables:
            return "Database contains no user tables."

        lines: list[str] = []
        for row in tables:
            table_name = row["name"]
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", table_name):
                continue
            cols = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
            count = conn.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
            col_desc = ", ".join(f"{c['name']} ({c['type']})" for c in cols)
            lines.append(f"- {table_name} (rows={count}): {col_desc}")
        return "\n".join(lines)
    except sqlite3.Error as e:
        return f"Error: SQL schema error - {str(e)}"
    finally:
        if conn is not None:
            conn.close()


@mcp_server.tool()
def run_query(sql_query: str) -> str:
    """执行只读 SQL 查询（SELECT 或 WITH CTE）统计数据库中的请求量、错误数、版本与部署记录。Executes a read-only SQL SELECT/WITH query."""
    db_path = get_db_path()
    if not os.path.exists(db_path):
        return f"Error: Database file not found at '{db_path}'. Run scripts/seed_demo.py first."

    if not sql_query or not sql_query.strip():
        return "Error: sql_query must not be empty"

    if _has_multiple_statements(sql_query):
        return "Error: Multiple SQL statements are not allowed"

    cleaned = _strip_leading_comments(sql_query)
    normalized = cleaned.lower()
    if not (normalized.startswith("select") or normalized.startswith("with")):
        return "Error: Only SELECT or WITH ... SELECT read-only queries are allowed"

    statement = sql_query.strip()
    if statement.endswith(";"):
        statement = statement[:-1].strip()

    max_rows = get_max_rows()
    timeout_seconds = max(0.05, get_timeout_ms() / 1000.0)
    conn: sqlite3.Connection | None = None

    try:
        conn = _open_readonly_connection(db_path)
        start_time = time.monotonic()

        def _progress() -> int:
            if (time.monotonic() - start_time) > timeout_seconds:
                return 1
            return 0

        conn.set_progress_handler(_progress, 1000)
        conn.set_authorizer(_read_only_authorizer)

        cursor = conn.execute(statement)
        rows = cursor.fetchmany(max_rows + 1)

        if not rows:
            return "Query executed successfully. No rows returned."

        truncated = len(rows) > max_rows
        if truncated:
            rows = rows[:max_rows]

        columns = rows[0].keys()
        result_lines = [" | ".join(columns)]
        for row in rows:
            result_lines.append(" | ".join(str(row[col]) for col in columns))

        if truncated:
            result_lines.append(f"... (truncated to {max_rows} rows)")

        return "\n".join(result_lines)

    except sqlite3.OperationalError as e:
        msg = str(e)
        if "interrupted" in msg.lower():
            return f"Error: SQL query timed out after {timeout_seconds:.2f}s"
        if "not authorized" in msg.lower():
            return f"Error: SQL operation rejected by read-only authorizer - {msg}"
        return f"Error: SQL error - {msg}"
    except sqlite3.DatabaseError as e:
        msg = str(e)
        if "not authorized" in msg.lower():
            return f"Error: SQL operation rejected by read-only authorizer - {msg}"
        return f"Error: SQL error - {msg}"
    except Exception as e:
        return f"Error: Unexpected SQL error - {str(e)}"
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
