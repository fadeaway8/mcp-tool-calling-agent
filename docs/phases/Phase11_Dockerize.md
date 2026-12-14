# Phase 11: Dockerize the Project

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 11-la namма முழு agent-ஐயும் (agent + ella MCP servers) **portable Docker container**-ஆ package பண்ணோம் — "works on my machine" problem தீர்க்க.

1. Docker Desktop install/verify பண்ணோம்
2. **`.dockerignore`** create பண்ணோம் — `venv/`, `.env`, `.git/` maадிрியவை image-க்குள்ள சேராம் தடுக்க
3. **`Dockerfile`** create பண்ணோம் — Python 3.11-slim base image, dependencies முதலே install பண்ணி (layer caching benefit), appuram code copy பண்ணி, agent-ஐ default command-ஆ run பண்ணும்படி
4. **`docker-compose.yml`** create பண்ணோம் — `.env` secrets inject பண்ண, Prometheus port (8000) expose பண்ண, SQLite data persist பண்ண (`volumes`), host machine-ல run aагுra Ollama-ஐ container-க்குள்ள இருந்து அணுக (`host.docker.internal`)
5. **`agent/agent_core.py`**-ல `OLLAMA_URL`-ஐ hardcoded value-ல இருந்து **environment-variable-configurable** ஆக்கினோம் (`OLLAMA_HOST_OVERRIDE`) — local run and Docker run **rண்டு scenarios-லும்** same code work aагும்படி
6. **Windows-to-Linux compatibility issue** (`pywin32` dependency) troubleshoot பண்ணி fix பண்ணோம் — Docker-க்கு மட்டும் ஒரு filtered `requirements-docker.txt` create பண்ணி, Windows-only packages exclude பண்ணோம்
7. `docker compose build` + `docker compose up` successfully run பண்ணி, container-க்குள்ள முழு agent flow (file tool + SQL tool, host Ollama connectivity) verify பண்ணோம்

**Concept Recap (Analogy):** Munadி namма kitchen ஒரே building-ல mattum operate aагும். Ippo namма entire kitchen-ஐ (code + dependencies + runtime) ஒரு **portable shipping container**-ஆ package பண்ணிருக்கோம் — idhு எந்த machine-லும் (colleague laptop, cloud server, future Kubernetes cluster) அதே maadிрியே ஓடும்.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`

**Root Cause:**
Docker CLI (terminal commands) install aагி இருந்தது, aana **Docker Desktop application** (background "engine" service) **running-ஆ இல்ல**. Docker commands வேலை பண்ண, Docker Desktop app திறந்து, fully started-ஆ இருக்கனும்.

**Analogy:** Car key (Docker CLI command) vைச்சிருக்கீங்க, aana car engine (Docker Desktop) start பண்ணவே இல்ல — key turn பண்ணினாலும் car ஓடாது.

**Fix:**
1. Windows Start Menu-ல "Docker Desktop" search பண்ணி open பண்ணோம்
2. System tray-ல whale icon **steady** (not animated/loading) aагும் varைக்கும் wait பண்ணோம்
3. `docker ps` vaзhi verify பண்ணி confirm பண்ணோம்
4. Appuram `docker compose build` மறுபடியும் run பண்ணோம்

---

### Error 2: `ERROR: Could not find a version that satisfies the requirement pywin32==312` (during `docker compose build`)

**Full Error:**
```
> [4/5] RUN pip install --no-cache-dir -r requirements.txt:
ERROR: Could not find a version that satisfies the requirement pywin32==312 (from versions: none)
ERROR: No matching distribution found for pywin32==312
failed to solve: process "/bin/sh -c pip install --no-cache-dir -r requirements.txt" did not complete successfully: exit code: 1
```

**Root Cause:**
`pywin32` nு package **Windows OS-specific** — Windows API access (registry, services) பண்ண use aагுтул். Namма Windows machine-ல `pip freeze` பண்ணும்போது idhу automatically namма `requirements.txt`-ல சேர்ந்தது (`mcp` package-oda dependency chain vaзhi). Aana Docker image **Linux-based** (`python:3.11-slim`) — Linux-ல `pywin32` **concept-ஆவே applicable இல்ல**, adhுனா install முடியவே முடியாது.

**Analogy:** Windows-specific ஒரு tool-ஐ, universal (Linux) toolbox-க்கு அனுப்பினீங்க — அங்க அது வேலைக்கு வராது, package பண்ணவே முடியாது.

**Fix:**
1. Original `requirements.txt`-ஐ touch பண்ணாம (local Windows dev-க்கு அது தேவை) vைத்தோம்
2. Docker-க்கு மட்டும் ஒரு **separate `requirements-docker.txt`** create பண்ணோம் — அதே content, aana `pywin32==312` line remove பண்ணி
3. `Dockerfile`-ல `COPY requirements.txt` / `RUN pip install -r requirements.txt`-ஐ `requirements-docker.txt`-ஐ use பண்ணும்படி மாற்றோம்
4. Rebuild பண்ணோம் — clean-ஆ success aаyíруக்கு

**📌 Future Reference:** Windows-ல develop பண்ணும் project-ஐ Linux container-ல deploy பண்ணும்போது, always `requirements.txt`-ல OS-specific packages (`pywin32`, `pypiwin32`, `winshell` maадிрியவை) இருக்கா nு check பண்ணனும் — idha Docker-க்கு separate filtered requirements file vைச்சு handle பண்ணுவது standard practice.

---

## 3. Final Working Code

### `.dockerignore`

```
venv/
__pycache__/
*.pyc
.env
.git/
.gitignore
*.md
data/
tests/
.pytest_cache/
```

### `Dockerfile`

```dockerfile
# Phase 11: Dockerfile for the MCP Tool-Calling Agent
# Bundles the agent + all MCP servers (they communicate via stdio subprocess,
# so they must live in the same container).

FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (better layer caching - only re-installs
# if requirements change, not on every code change).
# Uses requirements-docker.txt which excludes Windows-only packages
# (like pywin32) that don't apply inside this Linux container.
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

# Copy the rest of the application code
COPY . .

# Expose the Prometheus metrics port (Phase 8)
EXPOSE 8000

# Default command: run the agent
CMD ["python", "-m", "agent.agent_core"]
```

### `docker-compose.yml`

```yaml
version: "3.9"

services:
  agent:
    build: .
    container_name: mcp-tool-agent
    env_file:
      - .env
    environment:
      # On Windows/Mac Docker Desktop, host.docker.internal resolves to
      # the host machine - this lets the container reach Ollama running
      # on your Windows machine.
      - OLLAMA_HOST_OVERRIDE=http://host.docker.internal:11434
    ports:
      - "8000:8000"   # Prometheus metrics
    volumes:
      - ./data:/app/data   # Persist the SQLite database outside the container
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

### `agent/agent_core.py` — Configurable Ollama URL (Key Change)

```python
import os

# Phase 11: OLLAMA_HOST_OVERRIDE is set by docker-compose.yml when running
# in a container. Locally (no Docker), it's unset, so we fall back to
# localhost - this makes the same code work in both environments.
OLLAMA_BASE = os.getenv("OLLAMA_HOST_OVERRIDE", "http://localhost:11434")
OLLAMA_URL = f"{OLLAMA_BASE}/api/chat"
```

*(Rest of `agent_core.py` unchanged from Phase 9 — full file preserved with this single environment-variable change applied at the top.)*

---

## 4. Final Working Commands (Reference)

```cmd
:: Verify Docker is installed and running
docker --version
docker ps

:: Create Docker-related files
type nul > .dockerignore
type nul > Dockerfile
type nul > docker-compose.yml
notepad .dockerignore
notepad Dockerfile
notepad docker-compose.yml

:: Create a Linux-safe requirements file (excludes pywin32)
type nul > requirements-docker.txt
notepad requirements-docker.txt

:: Update agent_core.py for configurable Ollama URL
notepad agent\agent_core.py

:: Ensure Ollama is running on the HOST machine before starting the container
ollama list

:: Build and run
docker compose build
docker compose up

:: Verify metrics (in a browser, while container is running)
:: http://localhost:8000/metrics

:: Stop
:: Ctrl+C, then:
docker compose down
```

---

## 5. Verified Output

```
mcp-tool-agent | [Result for read_file]: Hello MCP World
mcp-tool-agent | Agent: The content of the file test.txt is: Hello MCP World

mcp-tool-agent | [Result for run_query]: COUNT(*)
mcp-tool-agent | 3
mcp-tool-agent | Agent: The database contains 3 employees.

mcp-tool-agent | [Metrics server still running - visit http://localhost:8000/metrics to view]
mcp-tool-agent | [Press Ctrl+C to stop]
mcp-tool-agent exited with code 0
```

✅ Confirmed: The full agent (all 4 MCP servers + LLM tool-calling + auth + logging + metrics) runs correctly **inside a Docker container**, successfully reaches Ollama running on the **host machine** via `host.docker.internal`, and exits cleanly (`code 0`, no errors).

---

## 6. Important Notes / Warnings for Future Reference

- ⚠️ **Docker Desktop must be running (not just installed)** before any `docker` command works — check the system tray whale icon is steady before running `docker compose build`.
- ⚠️ **Windows-only packages break Linux container builds.** Whenever `pip freeze` is run on Windows, review `requirements.txt` for OS-specific packages before using it in a Docker build. Maintain a separate `requirements-docker.txt` if needed, rather than editing the main `requirements.txt` (which local Windows development still needs).
- ✅ **`host.docker.internal`** is the standard way for a container to reach services running on the host machine (Windows/Mac Docker Desktop). The `extra_hosts: - "host.docker.internal:host-gateway"` line in `docker-compose.yml` ensures this resolves correctly even on Linux hosts running Docker.
- ✅ **Environment-variable-configurable URLs** (like `OLLAMA_HOST_OVERRIDE`) are a key pattern for "works everywhere" code — the same `agent_core.py` runs correctly whether invoked locally (`python -m agent.agent_core`) or inside Docker (`docker compose up`), because the URL adapts automatically via `os.getenv(...)`.
- ✅ **`volumes: ./data:/app/data`** ensures the SQLite database persists across container restarts/rebuilds — without this, a fresh container would start with an empty `employees` table each time (since `ensure_db_exists()` recreates it if missing).
- ⚠️ **All 4 MCP servers currently live in the same container** (stdio subprocess model) — they cannot yet be split into separate containers without switching to HTTP/SSE transport. This is a known architectural constraint to revisit if/when Phase 12/13 scaling requires independently-scalable servers.
- 📌 **Prometheus itself is not yet containerized** — Phase 11 exposes the `/metrics` endpoint from the agent container, but an actual Prometheus server to *scrape* that endpoint (plus Grafana for dashboards) is a natural next addition, either in this phase's `docker-compose.yml` or as part of Kubernetes manifests in Phase 12.

---

## 7. Next Phase

**Phase 12:** Kubernetes deployment — namма single-container Docker setup-ஐ, Kubernetes manifests (Deployments, Services, ConfigMaps, Secrets)-ஆ convert பண்ணுவோம், production-grade orchestration (auto-restart, scaling, health checks) கிடைக்க.
