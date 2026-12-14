"""Boundary and permission tests for File, SQL, Calculation, and RBAC (Day 3)."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from auth.auth_manager import AuthManager, AuthorizationError
from scripts.seed_demo import seed_demo
from servers.file_server import list_files, read_file
from servers.python_server import calculate
from servers.sql_server import get_schema, run_query


@pytest.fixture
def demo_env(tmp_path, monkeypatch):
    data_dir = tmp_path / "demo_data"
    sibling_dir = tmp_path / "demo_data_evil"
    sibling_dir.mkdir(parents=True, exist_ok=True)
    (sibling_dir / "secret.txt").write_text("sibling secret", encoding="utf-8")

    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("outside secret", encoding="utf-8")

    monkeypatch.setenv("TOOL_DATA_ROOT", str(data_dir))
    monkeypatch.setenv("SQL_DB_PATH", str(data_dir / "metrics.db"))
    seed_demo(data_root=data_dir, db_path=data_dir / "metrics.db")

    # Create a forbidden .env inside data_dir as well as oversized & disallowed files
    (data_dir / ".env").write_text("SECRET=123", encoding="utf-8")
    (data_dir / "script.py").write_text("print('bad')", encoding="utf-8")
    (data_dir / "huge.txt").write_text("A" * 1024, encoding="utf-8")

    return {
        "data_dir": data_dir,
        "sibling_dir": sibling_dir,
        "outside_file": outside_file,
    }


def test_file_boundaries_reject_dangerous_and_allow_valid(demo_env, monkeypatch):
    # Allowed files in dedicated directory
    listed = list_files()
    assert "metrics_spec.md" in listed
    assert "service_errors.log" in listed
    assert ".env" not in listed

    spec = read_file("metrics_spec.md")
    assert "SUM(error_count)" in spec
    log_text = read_file("service_errors.log")
    assert "timeout_rate_spike" in log_text

    # Rejected cases
    assert "Access denied" in read_file(".env")
    assert "Access denied" in read_file("../outside.txt")
    assert "Access denied" in read_file(str(demo_env["sibling_dir"] / "secret.txt"))
    assert "Access denied" in read_file("script.py")

    monkeypatch.setenv("FILE_MAX_BYTES", "100")
    assert "exceeds maximum" in read_file("huge.txt")

    # External symlink test (real symlink if OS permits, otherwise realpath monkeypatch check)
    link_path = demo_env["data_dir"] / "escape_link.txt"
    try:
        os.symlink(demo_env["outside_file"], link_path)
    except OSError:
        monkeypatch.setattr(
            "servers.file_server.os.path.realpath",
            lambda p: str(demo_env["outside_file"]) if "escape_link.txt" in str(p) else os.path.abspath(p),
        )
    assert "Access denied" in read_file("escape_link.txt")


def test_sql_boundaries_reject_writes_and_allow_select_cte(demo_env, monkeypatch):
    schema = get_schema()
    assert "request_logs" in schema
    assert "deployments" in schema

    # Valid queries: normal SELECT, aggregation, CTE
    res_agg = run_query("SELECT version, SUM(error_count) AS errs FROM request_logs GROUP BY version ORDER BY version")
    assert "v1.1 | 375" in res_agg

    res_cte = run_query(
        "WITH agg AS (SELECT version, SUM(total_requests) AS reqs FROM request_logs GROUP BY version) "
        "SELECT version, reqs FROM agg WHERE version = 'v2.0'"
    )
    assert "v2.0 | 50000" in res_cte

    # Rejected writes / DDL / ATTACH / multi-statement
    assert "Error:" in run_query("INSERT INTO request_logs (log_date, version, total_requests, error_count, region) VALUES ('2026-12-07', 'v3', 1, 0, 'x')")
    assert "Error:" in run_query("DELETE FROM request_logs")
    assert "Error:" in run_query("DROP TABLE request_logs")
    assert "Error:" in run_query("ATTACH DATABASE ':memory:' AS evil")
    assert "Error:" in run_query("PRAGMA table_info(request_logs)")
    assert "Error:" in run_query("SELECT 1; DROP TABLE request_logs")

    # Row limit enforcement
    monkeypatch.setenv("SQL_MAX_ROWS", "2")
    limited = run_query("SELECT id, version FROM request_logs ORDER BY id")
    assert "truncated to 2 rows" in limited

    # Timeout enforcement via recursive CTE heavy query
    monkeypatch.setenv("SQL_TIMEOUT_MS", "50")
    slow = run_query(
        "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x < 10000000) "
        "SELECT COUNT(*) FROM cnt"
    )
    assert "timed out" in slow.lower() or "error:" in slow.lower()


def test_calculation_boundaries_reject_unsafe_ast_and_allow_math():
    # Valid metrics calculations
    assert float(calculate("(375 / 25000 - 200 / 20000) * 100")) == pytest.approx(0.5)
    assert float(calculate("round(250 / 50000 * 100, 2)")) == pytest.approx(0.5)
    assert float(calculate("abs(-1.5) + min(2, 3)")) == pytest.approx(3.5)

    # Blocked unsafe expressions
    assert "Error:" in calculate("__import__('os').system('echo hi')")
    assert "Error:" in calculate("(1).__class__.__bases__")
    assert "Error:" in calculate("2 ** 1000")
    assert "Error:" in calculate("1 + " * 160 + "1")
    assert "Error:" in calculate("1 / 0")


def test_role_permission_boundaries():
    auth = AuthManager()
    # viewer can read files, cannot query SQL or run calculate
    auth.authorize("viewer", "file__read_file")
    with pytest.raises(AuthorizationError):
        auth.authorize("viewer", "sql__run_query")
    with pytest.raises(AuthorizationError):
        auth.authorize("viewer", "calc__calculate")
