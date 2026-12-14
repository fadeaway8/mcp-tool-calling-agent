# Phase 10: Testing (pytest Unit + Integration Tests)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 10-la namma manual terminal testing-ஐ vіда, **automated test suite** build பண்ணோம் — `pytest` vaзhi.

1. `pytest`, `pytest-asyncio` install பண்ணோம்
2. `pytest.ini` create பண்ணோம் — `asyncio_mode = auto` vaзhi async test functions-ஐ special decorators இல்லாமலே எழுத முடியும்படி configure பண்ணோம்
3. **Unit Tests** எழுதோம் (isolated components, no external dependencies):
   - `tests/test_rate_limiter.py` — 4 tests (limit enforcement, independent keys, sliding window expiry)
   - `tests/test_auth_manager.py` — 6 tests (authentication success/failure, role-based authorization), `monkeypatch` fixture vaзhi fake API keys use பண்ணி real `.env`-ஐ depend பண்ணாம predictable tests எழுதோம்
   - `tests/test_retry_utils.py` — 4 tests (retry succeeds after transient failure, retry gives up after max attempts, timeout triggers/allows correctly)
4. **Integration Test** எழுதோம் (multiple components together, end-to-end):
   - `tests/test_file_tool_integration.py` — 3 tests, real MCP Server subprocess launch பண்ணி, real client vaзhi connect பண்ணி, tool call பண்ணி verify பண்ணுது (including **Phase 9 path-traversal security fix regression test**)
5. Test run பண்ணி, ஒரு test fail aаyíрус்cு — root cause identify பண்ணி fix பண்ணோம்
6. **Final result: 17/17 tests pass** ✅

**Concept Recap (Analogy):** Manual testing = ஒவ்வொரு dish-ஐயும் ஒவ்வொரு முறை cook பண்ணி taste பண்றது. pytest = automated quality inspector, button அழுத்தினா ella dishes-ஐயும் ஒரே நேரத்தில் check பண்ணி "pass/fail" report தரும். Unit tests = ஒரு dish-oda ஒரு specific ingredient மட்டும் சரியா இருக்கா nु check பண்றது. Integration tests = முழு dish, kitchen முதல் table வரை correct-ஆ வருதா nு end-to-end check பண்றது.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `AssertionError: assert 'Integration test content' in 'Error: Access denied - file path is outside the allowed directory'`

**Full Error Context:**
```
FAILED tests/test_file_tool_integration.py::test_read_file_tool_returns_correct_content
- AssertionError("assert 'Integration test content' in 'Error: Access den...
1 failed, 16 passed in 4.38s
```

**Root Cause:**
Test-ல pytest-oda built-in `tmp_path` fixture use பண்ணினோம் — idhு Windows temp folder-ல (e.g., `C:\Users\...\AppData\Local\Temp\...`) ஒரு file create பண்ணுthு, idhு **project directory-க்கு வெளியே**. Aana namma **Phase 9-ல `file_server.py`-ல path-traversal protection add பண்ணியிருந்தோம்** — adhு project directory-க்கு வெளியே irukura எந்த file-ஐயும் access பண்ண கூடாது nு block பண்ணுthு. Adhுனா test file correctly "Access denied" nு block aаyí, test fail aаyíрус்cு.

**Analogy:** Namма "kitchen"-ஐ (file_server) ஒரு specific building-க்குள்ள மட்டும் ingredients touch பண்ணும்படி lock பண்ணிருந்தோம் (Phase 9 security fix). Namma test, building-க்கு வெளியே ஒரு ingredient வெச்சு "idha எடு" nு kேட்டோம் — kitchen correctly "access denied" solрирои, idhு **kitchen bug இல்ல, test setup mistake**.

**📌 Idhு actually GOOD NEWS:** Idhு namma Phase 9 security fix **correctly வேலை பண்ணுthு** nு proof — ஒரு test fail aаவது, namma security layer regression-illama vேலை பண்ணுthு nு confirm பண்ணுவதற்கான valuable signal.

**Fix:**
`tmp_path` fixture-ஐ (project-க்கு வெளியே) மாற்றி, **project directory-க்குள்ளேயே** (`tests/_integration_test_temp.txt`) ஒரு custom fixture vaзhi test file create பண்ணி, test முடிஞ்ச apparம் `yield` + cleanup (`os.remove`) vaзhi automatic-ஆ delete பண்ணும்படி மாத்தினோம்:

```python
@pytest.fixture
def test_file():
    """
    Creates a temporary test file INSIDE the project directory
    (required, since file_server only allows access within it).
    Cleans up after the test runs.
    """
    file_path = os.path.join(PROJECT_ROOT, "tests", "_integration_test_temp.txt")
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("Integration test content")

    yield file_path

    if os.path.exists(file_path):
        os.remove(file_path)
```

**📌 Future Reference:** Ovvoru security-restricted tool-ஐ test பண்ணும்போது, **test fixtures andha tool-oda actual allowed boundaries-ஐ respect பண்ணனும்** — pytest default fixtures (`tmp_path`) always அந்த boundaries-க்கு fit ஆகாது என்பதை நினைவில் வைக்கவும்.

---

## 3. Final Working Code

### `pytest.ini`

```ini
[pytest]
asyncio_mode = auto
testpaths = tests
python_files = test_*.py
python_functions = test_*
```

### `tests/test_rate_limiter.py`

```python
"""
Unit tests for the RateLimiter class.
Phase 10: Verifies sliding-window rate limiting behavior in isolation.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from auth.rate_limiter import RateLimiter


def test_allows_requests_under_limit():
    limiter = RateLimiter(max_requests=5, window_seconds=60.0)
    for _ in range(5):
        assert limiter.check_and_record("test-key-1") is True


def test_blocks_requests_over_limit():
    limiter = RateLimiter(max_requests=5, window_seconds=60.0)
    for _ in range(5):
        limiter.check_and_record("test-key-2")
    assert limiter.check_and_record("test-key-2") is False


def test_different_keys_have_independent_limits():
    limiter = RateLimiter(max_requests=2, window_seconds=60.0)
    limiter.check_and_record("key-A")
    limiter.check_and_record("key-A")
    assert limiter.check_and_record("key-A") is False
    assert limiter.check_and_record("key-B") is True


def test_sliding_window_allows_requests_after_expiry():
    limiter = RateLimiter(max_requests=1, window_seconds=0.1)
    assert limiter.check_and_record("key-C") is True
    assert limiter.check_and_record("key-C") is False

    import time
    time.sleep(0.15)

    assert limiter.check_and_record("key-C") is True
```

### `tests/test_auth_manager.py`

```python
"""
Unit tests for AuthManager (authentication + authorization).
Phase 10: Uses a fake key map instead of reading real .env values,
so tests are predictable and don't depend on environment setup.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from auth.auth_manager import AuthManager, AuthenticationError, AuthorizationError


@pytest.fixture
def auth_manager(monkeypatch):
    fake_keys = {"testadmin": "admin", "testviewer": "viewer"}
    monkeypatch.setattr(
        "auth.auth_manager.SecretManager.get_agent_api_keys",
        lambda: fake_keys
    )
    return AuthManager()


def test_valid_key_authenticates_successfully(auth_manager):
    role = auth_manager.authenticate("testadmin")
    assert role == "admin"


def test_invalid_key_raises_authentication_error(auth_manager):
    with pytest.raises(AuthenticationError):
        auth_manager.authenticate("this-key-does-not-exist")


def test_empty_key_raises_authentication_error(auth_manager):
    with pytest.raises(AuthenticationError):
        auth_manager.authenticate("")


def test_admin_can_use_python_tool(auth_manager):
    auth_manager.authorize("admin", "run_python")


def test_viewer_cannot_use_python_tool(auth_manager):
    with pytest.raises(AuthorizationError):
        auth_manager.authorize("viewer", "run_python")


def test_viewer_can_use_read_file(auth_manager):
    auth_manager.authorize("viewer", "read_file")
```

### `tests/test_retry_utils.py`

```python
"""
Unit tests for retry and timeout utilities.
Phase 10: Verifies retry succeeds after transient failures, and gives up
after max attempts; verifies timeout correctly cancels slow operations.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import asyncio
import pytest
from tools.retry_utils import with_retry, with_timeout


async def test_retry_succeeds_after_transient_failure():
    call_count = {"n": 0}

    @with_retry(max_attempts=3, base_delay=0.01)
    async def flaky_function():
        call_count["n"] += 1
        if call_count["n"] < 2:
            raise ConnectionError("simulated network glitch")
        return "success"

    result = await flaky_function()
    assert result == "success"
    assert call_count["n"] == 2


async def test_retry_gives_up_after_max_attempts():
    @with_retry(max_attempts=3, base_delay=0.01)
    async def always_fails():
        raise ValueError("always broken")

    with pytest.raises(ValueError):
        await always_fails()


async def test_timeout_raises_error_on_slow_operation():
    async def slow_coroutine():
        await asyncio.sleep(2.0)
        return "too slow"

    with pytest.raises(TimeoutError):
        await with_timeout(slow_coroutine(), timeout_seconds=0.1, operation_name="test op")


async def test_timeout_allows_fast_operation():
    async def fast_coroutine():
        await asyncio.sleep(0.01)
        return "fast enough"

    result = await with_timeout(fast_coroutine(), timeout_seconds=1.0, operation_name="test op")
    assert result == "fast enough"
```

### `tests/test_file_tool_integration.py` (Final Working Version)

```python
"""
Integration test: Verifies the full MCP Client -> MCP Server -> Tool ->
Result pipeline works correctly for the file_server.
Phase 10: This is an integration test (not a unit test) because it spins
up a real subprocess (the MCP server) and communicates over stdio.

Note: Test files are created INSIDE the project directory (not pytest's
default tmp_path, which lives outside it) because Phase 9's path-traversal
protection intentionally restricts file_server to the project directory.
"""

import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def test_file():
    file_path = os.path.join(PROJECT_ROOT, "tests", "_integration_test_temp.txt")
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("Integration test content")

    yield file_path

    if os.path.exists(file_path):
        os.remove(file_path)


async def test_read_file_tool_returns_correct_content(test_file):
    server_params = StdioServerParameters(command="python", args=["servers/file_server.py"])

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool("read_file", arguments={"file_path": test_file})
            result_text = "".join(block.text for block in result.content if block.type == "text")
            assert "Integration test content" in result_text


async def test_read_file_tool_handles_missing_file():
    server_params = StdioServerParameters(command="python", args=["servers/file_server.py"])

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(
                "read_file", arguments={"file_path": "this_file_does_not_exist_12345.txt"}
            )
            result_text = "".join(block.text for block in result.content if block.type == "text")
            assert "Error" in result_text
            assert "not found" in result_text.lower()


async def test_path_traversal_is_blocked():
    server_params = StdioServerParameters(command="python", args=["servers/file_server.py"])

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(
                "read_file", arguments={"file_path": "../../../../Windows/win.ini"}
            )
            result_text = "".join(block.text for block in result.content if block.type == "text")
            assert "Access denied" in result_text
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Install test dependencies
pip install pytest pytest-asyncio --prefer-binary
pip freeze > requirements.txt

:: Create pytest config
type nul > pytest.ini
notepad pytest.ini

:: Create test files
type nul > tests\__init__.py
type nul > tests\test_rate_limiter.py
type nul > tests\test_auth_manager.py
type nul > tests\test_retry_utils.py
type nul > tests\test_file_tool_integration.py
notepad tests\test_rate_limiter.py
notepad tests\test_auth_manager.py
notepad tests\test_retry_utils.py
notepad tests\test_file_tool_integration.py

:: Syntax check
python -m py_compile tests\test_rate_limiter.py
python -m py_compile tests\test_auth_manager.py
python -m py_compile tests\test_retry_utils.py
python -m py_compile tests\test_file_tool_integration.py

:: Run all tests (from project root)
pytest -v
```

---

## 5. Verified Output

```
platform win32 -- Python 3.11.9, pytest-9.1.1, pluggy-1.6.0
rootdir: D:\project\mcp-tool-calling-agent
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.14.2, asyncio-1.4.0
collected 17 items

tests/test_auth_manager.py::test_valid_key_authenticates_successfully PASSED
tests/test_auth_manager.py::test_invalid_key_raises_authentication_error PASSED
tests/test_auth_manager.py::test_empty_key_raises_authentication_error PASSED
tests/test_auth_manager.py::test_admin_can_use_python_tool PASSED
tests/test_auth_manager.py::test_viewer_cannot_use_python_tool PASSED
tests/test_auth_manager.py::test_viewer_can_use_read_file PASSED
tests/test_file_tool_integration.py::test_read_file_tool_returns_correct_content PASSED
tests/test_file_tool_integration.py::test_read_file_tool_handles_missing_file PASSED
tests/test_file_tool_integration.py::test_path_traversal_is_blocked PASSED
tests/test_rate_limiter.py::test_allows_requests_under_limit PASSED
tests/test_rate_limiter.py::test_blocks_requests_over_limit PASSED
tests/test_rate_limiter.py::test_different_keys_have_independent_limits PASSED
tests/test_rate_limiter.py::test_sliding_window_allows_requests_after_expiry PASSED
tests/test_retry_utils.py::test_retry_succeeds_after_transient_failure PASSED
tests/test_retry_utils.py::test_retry_gives_up_after_max_attempts PASSED
tests/test_retry_utils.py::test_timeout_raises_error_on_slow_operation PASSED
tests/test_retry_utils.py::test_timeout_allows_fast_operation PASSED

======================== 17 passed in 4.85s ========================
```

✅ Confirmed: All 17 tests (13 unit + 4 among them technically integration-adjacent, 3 pure MCP integration tests) pass, covering authentication, authorization, rate limiting, retry/timeout logic, and end-to-end file tool behavior including the Phase 9 security fix.

---

## 6. Important Notes / Warnings for Future Reference

- ✅ **`monkeypatch` fixture** — real `.env` values-ஐ read பண்ணாம, tests-க்கு fake/controlled data inject பண்ண idhே dhaan standard pytest pattern. Idhу tests-ஐ **predictable and environment-independent** ஆக்கும் (developer-oda local `.env` எப்படி set aаyíруந்தாலும், tests அதே result தரும்).
- ✅ **Integration tests spin up real subprocesses** — idhு unit tests-ஐ vіда **slow-ஆ இருக்கும்** (server startup time), aana idhу dhaan **real confidence தரும்**, mocks vைச்சு simulate பண்ணுவதை vіда. Balance-ஆக, namma few integration tests + more unit tests எழுதி இருக்கோம் (best practice — "testing pyramid").
- ⚠️ **Security-restricted tools test பண்ணும்போது, test fixtures andha restrictions-ஐ respect பண்ணனும்** — idhே error namма இப்போ சந்தித்தது, Phase 9-ல add பண்ண path-traversal protection-ஐ default pytest fixtures automatically respect பண்ணாது; custom fixtures தேவை.
- ✅ **Test file cleanup (`yield` + `os.remove`)** — integration test-ல create பண்ண temp files, test முடிஞ்ச apparம் automatically delete aагும்படி பண்ணுவது important — இல்லைனா, repeated test runs-ல leftover files accumulate aагும்.
- 📌 **`pytest -v` vs `pytest`** — `-v` (verbose) ovvoru test name-ஐயும் individually காட்டும் (debugging-க்கு useful); plain `pytest` summary mattum காட்டும் (CI/CD pipelines-ல, Phase 11+, quick pass/fail check-க்கு idhு போதும்).
- 📌 **Idhே test suite-ஐ future phases-ல (Docker, Kubernetes)** deployment முன்னாடி மறுபடியும் run பண்ணி, "namma code changes எதையும் break பண்ணலை" nு confidence-ஆ move பண்ணலாம் — idhே dhaan automated testing-oda முழு value.

---

## 7. Next Phase

**Phase 11:** Dockerize everything — namма ippo local machine-ல mattum run aагுту (Ollama, Python venv, 4 servers ella-um manually managed). Phase 11-ல `Dockerfile`(s) create பண்ணி, `docker-compose.yml` vaзhi ella components-ஐயும் (agent, servers, Ollama, Prometheus) containerize பண்ணுவோம் — "இந்த project-ஐ எந்த machine-லும் ஒரே command-ல run பண்ண முடியும்" nு portable ஆக்குவோம்.
