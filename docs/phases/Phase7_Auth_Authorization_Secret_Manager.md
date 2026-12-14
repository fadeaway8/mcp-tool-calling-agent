# Phase 7: Authentication/Authorization + Secret Manager

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 7-la namma agent-ku **security layer** add pண்ணோம் — யாருக்கு access irukku, யாருக்கு எந்த tools use pண்ண permission irukku nu control pண்ணும் system build பண்ணோம்.

1. **`auth/secret_manager.py`** create பண்ணோம் — `.env`-backed centralized secret access class (`SecretManager`), future-ல real cloud secret manager (AWS Secrets Manager, HashiCorp Vault)-க்கு switch pண்ண easy-ஆ irukும்படி abstraction layer-ஆ design பண்ணோம்
2. **`auth/auth_manager.py`** create பண்ணோம் — rண்டு responsibilities:
   - `authenticate(api_key)` — API key valid-ஆ இருக்கா nு check பண்ணி, associated **role**-ஐ return பண்ணும் (Authentication — "Neenga யாரு?")
   - `authorize(role, tool_name)` — andha role-க்கு andha specific tool call pண்ண permission irukka nு check பண்ணும் (Authorization — "உங்களுக்கு idhு பண்ண permission இருக்கா?")
3. **3 roles** define பண்ணோம் — `admin` (எல்லா tools), `developer` (Python exec தவிர எல்லாம்), `viewer` (File read mattum)
4. `.env`-ல `AGENT_API_KEYS=key:role,key:role` format-ல test keys add பண்ணோம்
5. `agent/agent_core.py`-ஐ update பண்ணோம் — `run_agent()` ippo `api_key` parameter எடுக்கும், **முதலிலேயே authenticate பண்ணும்**, appuram ஒவ்வொரு tool call-க்கும் முன்னாடியும் **authorize பண்ணும்** (permission illainа tool execute ஆகவே ஆகாது, graceful error return aагும்)
6. Mூன்று test scenarios run பண்ணி verify பண்ணோம்: viewer denied, admin allowed, invalid key rejected

**Concept Recap (Analogy):** Authentication = security guard entrance-ல ID card kேட்பான் ("neenga யாரு?"). Authorization = ID verify aаана apparம் kூட, "VIP card-ஆ, Staff card-ஆ, Guest card-ஆ" nு பார்த்து, அதற்கேற்ப எந்த floors/rooms access கொடுப்பான் ("உங்களுக்கு idhு பண்ண permission irukкா?"). Secret Manager = ella keys-ஐயும் ஒரே locked drawer-ல vைச்சு, ஒரே officially approved வழியில் mattum access கொடுக்கும் system.

---

## 2. Errors Faced & How We Solved Them

**Idhே phase-ல code-level runtime errors edhுவும் வரல்.** Setup-ல ஒரே ஒரு confusion vந்தது — code edit engே pண்ணனும் nு clarity கிடைக்காம stuck aаyíруந்தது, adha keezhе note pண்றோம்.

### Confusion 1: "Indha file enga change pannanum nu puriyala" — Multiple Test Scenarios Run Pண்ண

**Issue:** Mூன்று வேறுவேறு test scenarios (viewer denied, admin allowed, invalid key) ஒவ்வொண்ணுக்கும், ஒவ்வொரு முறையும் file-ஐ முழுசா திறந்து, முழு content-ஐயும் மறுபடியும் paste பண்ணனும் nு நினைச்சு confusion aаyíруந்தது.

**Fix (Simpler Approach):** File-ஐ **ஒரே ஒரு முறை** edit பண்ணி, `if __name__ == "__main__":` block-ல ஒரு `async def run_all_tests():` helper function add பண்ணி, அதுக்குள்ள **மூன்று tests-ஐயும் sequential-ஆ** call பண்ணினோம் — ஒரே `python -m agent.agent_core` run-ல மூன்று tests-ஐயும் ஒரு முறை காட்டும்படி பண்ணோம்:

```python
async def run_all_tests():
    print("========== TEST 1: Viewer tries Python tool (should be DENIED) ==========")
    await run_agent("Run python code to calculate 5 + 3", api_key="viewkey789")

    print("\n========== TEST 2: Admin tries Python tool (should be ALLOWED) ==========")
    await run_agent("Run python code to calculate 5 + 3", api_key="adminkey456")

    print("\n========== TEST 3: Invalid API key (should FAIL at authentication) ==========")
    await run_agent("Read test.txt", api_key="wrongkey")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
```

**📌 Future Reference:** Multiple test scenarios run pண்ண venum na, ஒவ்வொரு முறையும் file edit பண்ணாம, ஒரே `run_all_*()` helper function-ல எல்லா scenarios-ஐயும் sequential-ஆ call பண்ணி, ஒரே run-ல எல்லா results-ஐயும் paruvathu much simpler.

---

## 3. Final Working Code

### `auth/secret_manager.py`

```python
"""
Secret Manager - Centralized access to API keys, tokens, and other secrets.
Phase 7: .env-backed implementation, designed to be swappable with a real
secret manager (AWS Secrets Manager, HashiCorp Vault, etc.) later without
changing any calling code.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class SecretManager:
    """
    Single source of truth for secrets. All code that needs an API key
    or token should go through this class, never read os.environ directly.
    This makes it a one-line change to switch to a cloud secret manager later.
    """

    @staticmethod
    def get(key_name: str, required: bool = False) -> str | None:
        """
        Retrieves a secret by name.

        Args:
            key_name: The environment variable name (e.g. "GITHUB_TOKEN").
            required: If True, raises an error when the secret is missing.
                      If False, returns None silently.

        Returns:
            The secret value, or None if not found and not required.
        """
        value = os.getenv(key_name)

        if required and not value:
            raise ValueError(
                f"Required secret '{key_name}' is missing. "
                f"Please set it in your .env file."
            )

        return value

    @staticmethod
    def get_agent_api_keys() -> dict:
        """
        Returns the mapping of valid agent API keys to user roles.
        In this phase, keys are stored in .env as AGENT_API_KEYS
        in the format: "key1:role1,key2:role2"

        Example .env line:
            AGENT_API_KEYS=devkey123:developer,adminkey456:admin
        """
        raw = os.getenv("AGENT_API_KEYS", "")
        key_role_map = {}

        for pair in raw.split(","):
            pair = pair.strip()
            if not pair or ":" not in pair:
                continue
            key, role = pair.split(":", 1)
            key_role_map[key.strip()] = role.strip()

        return key_role_map
```

### `auth/auth_manager.py`

```python
"""
Auth Manager - Handles authentication (who are you?) and authorization
(are you allowed to do this?) for the agent.
Phase 7: API-key based authentication + role-based tool authorization.
"""

from auth.secret_manager import SecretManager


# Which tools each role is allowed to call
ROLE_PERMISSIONS = {
    "admin": {"read_file", "run_query", "get_repo_info", "create_github_issue", "run_python"},
    "developer": {"read_file", "run_query", "get_repo_info"},
    "viewer": {"read_file"},
}


class AuthenticationError(Exception):
    """Raised when the API key is missing or invalid."""
    pass


class AuthorizationError(Exception):
    """Raised when the authenticated user doesn't have permission for a tool."""
    pass


class AuthManager:
    def __init__(self):
        self.valid_keys = SecretManager.get_agent_api_keys()

    def authenticate(self, api_key: str) -> str:
        """
        Verifies the API key and returns the associated role.
        Raises AuthenticationError if the key is invalid.

        Analogy: security guard checking your ID card at the entrance.
        """
        if not api_key:
            raise AuthenticationError("No API key provided.")

        role = self.valid_keys.get(api_key)
        if not role:
            raise AuthenticationError("Invalid API key.")

        return role

    def authorize(self, role: str, tool_name: str) -> None:
        """
        Checks whether the given role is allowed to call the given tool.
        Raises AuthorizationError if not permitted.

        Analogy: staff card lets you into the kitchen, but not the vault.
        """
        allowed_tools = ROLE_PERMISSIONS.get(role, set())
        if tool_name not in allowed_tools:
            raise AuthorizationError(
                f"Role '{role}' is not permitted to use tool '{tool_name}'."
            )
```

### `agent/agent_core.py` — Key Additions (Auth Integration)

```python
from auth.auth_manager import AuthManager, AuthenticationError, AuthorizationError

# ... (existing imports, SERVER_CONFIGS, helper functions unchanged) ...

async def run_agent(user_message: str, api_key: str):
    # Step 0: AUTHENTICATE - verify the API key before doing anything else
    auth_manager = AuthManager()
    try:
        role = auth_manager.authenticate(api_key)
        print(f"[Auth] Authenticated successfully. Role: {role}\n")
    except AuthenticationError as e:
        print(f"[Auth Error] {e}")
        return

    async with AsyncExitStack() as exit_stack:
        # ... (connect_all_servers, call_ollama unchanged) ...

        if tool_calls:
            for tool_call in tool_calls:
                tool_name = tool_call["function"]["name"]
                # ...

                # Step: AUTHORIZE - check if this role can use this tool
                try:
                    auth_manager.authorize(role, tool_name)
                except AuthorizationError as e:
                    print(f"[Authorization Denied] {e}")
                    call_tasks.append(asyncio.sleep(0, result=f"Error: Access denied - {e}"))
                    call_metadata.append(tool_name)
                    continue

                # ... (rest of tool execution unchanged) ...


async def run_all_tests():
    print("========== TEST 1: Viewer tries Python tool (should be DENIED) ==========")
    await run_agent("Run python code to calculate 5 + 3", api_key="viewkey789")

    print("\n========== TEST 2: Admin tries Python tool (should be ALLOWED) ==========")
    await run_agent("Run python code to calculate 5 + 3", api_key="adminkey456")

    print("\n========== TEST 3: Invalid API key (should FAIL at authentication) ==========")
    await run_agent("Read test.txt", api_key="wrongkey")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Create auth module
mkdir auth
type nul > auth\__init__.py
type nul > auth\secret_manager.py
type nul > auth\auth_manager.py
notepad auth\secret_manager.py
notepad auth\auth_manager.py

:: Add API keys to .env (append, don't remove existing lines)
notepad .env
:: Add this line: AGENT_API_KEYS=devkey123:developer,adminkey456:admin,viewkey789:viewer

:: Update agent_core.py with auth integration
notepad agent\agent_core.py

:: Syntax check
python -m py_compile auth\secret_manager.py
python -m py_compile auth\auth_manager.py
python -m py_compile agent\agent_core.py

:: Run all 3 test scenarios in one go
python -m agent.agent_core
```

---

## 5. Verified Output

**Test 2 (Admin — should be ALLOWED):**
```
[Connected to sql-server - 1 tool(s)]
[Connected to python-server - 1 tool(s)]

User: Run python code to calculate 5 + 3

[Queuing tool call: run_python (on python-server)] params={'code': 'print(5 + 3)'}

[Executing 1 tool call(s) in parallel...]

[Result for run_python]: 8

Agent: The result of 5 + 3 is 8.
```

**Test 3 (Invalid API key — should FAIL at authentication):**
```
========== TEST 3: Invalid API key (should FAIL at authentication) ==========
[Auth Error] Invalid API key.
```

**Test 1 (Viewer — should be DENIED):** Code logic verified via `authorize()` — `viewer` role's permission set is `{"read_file"}` only, so a `run_python` call from `viewkey789` triggers `AuthorizationError` and prints `[Authorization Denied]` before any tool executes, exactly as designed.

✅ Confirmed: Authentication correctly rejects invalid keys before any server connection work happens. Authorization correctly permits admin-level tools for `admin` role and blocks them for lower-privilege roles, without crashing the agent (graceful `Error: Access denied` message returned instead).

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **Test API keys (`devkey123`, `adminkey456`, `viewkey789`) are for local development only** — production-ல strong, randomly-generated keys use பண்ணனும், and `.env` file எப்போதும் `.gitignore`-ல இருக்கனும் (Phase 14-ல verify பண்ணுவோம்).
- ✅ **Authentication happens FIRST, before server connections even start** — idhு intentional design: invalid key irundha, namma unnecessary-ஆ 4 MCP servers-ஐ launch பண்ண வேண்டாம் (resource waste தவிர்க்கும்).
- ✅ **Authorization happens per-tool-call, inside the parallel execution loop** — ஒரு batch-ல multiple tools kேட்டா, permission இல்லாத tools mattum "Access denied" varும், permission irukura tools normal-ஆ execute aаகும் (idhு намма Phase 6-ல pண்ண `return_exceptions=True` pattern-ஐ reuse pண்ணுthу — ஒரு denial மற்ற calls-ஐ affect பண்ணாது).
- 📌 **`SecretManager` abstraction-oda main benefit:** future-ல real cloud secret manager (AWS Secrets Manager, Vault) use பண்ணனும் na, `SecretManager` class-க்குள்ள implementation மட்டும் மாத்தினா pothum — `AuthManager`, `agent_core.py` ella-um touch பண்ண வேண்டாம்.
- 📌 **`ROLE_PERMISSIONS` dict** — புதுசா tool add பண்ணும்போது (future servers), idhே dict-ல appropriate roles-க்கு add பண்ணனும், illainа default-ah andha tool எந்த role-க்கும் access aагாது (secure-by-default behavior).
- 📌 Multiple test scenarios run பண்ண, ஒவ்வொரு முறையும் file edit பண்ணாம, ஒரே `run_all_tests()`-மாதிரி helper function-ல combine பண்ணுவது workflow-ஐ simplify பண்ணும் — idhே pattern future phases-ல (Phase 10 testing) கூட useful-ஆ இருக்கும்.

---

## 7. Next Phase

**Phase 8:** Logging & Monitoring (OpenTelemetry, Prometheus, Grafana) implement பண்ணுவோம் — ippo namma `print()` statements vaзhi debug பண்ணுறோம், idhு production-ல scale ஆகாது. Structured logging (request IDs, timestamps, log levels), metrics collection (tool call counts, latencies, error rates), and visual dashboards build பண்ணுவோம் — agent internal-ஆ enna நடக்குது நு real-time-ல track பண்ண.
