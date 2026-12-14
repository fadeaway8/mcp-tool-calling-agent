# Phase 13: Advanced Scaling (Redis-Backed Distributed Rate Limiting)

**Project:** MCP Server + Tool Calling Agent
**Status:** ✅ Complete
**Date:** August 2026

---

## 1. Summary - Andha Phase-la Enna Pannoam

Phase 13-la namма in-memory rate limiter-oda **multi-replica limitation**-ஐ fix பண்ணி, **Redis-backed shared state** vaзhi true horizontal scaling-க்கு agent-ஐ தயார் பண்ணோம்.

1. **Problem identify பண்ணோம்:** Phase 9-ல pண்ண `RateLimiter` in-memory Python dict use பண்ணுтோ — multiple agent pods (Kubernetes `replicas: 3+`) run aагினா, ஒவ்வொரு pod-க்கும் **தனித்தனி memory**, adhуனா rate limit correctly enforce aагாது (each pod thinks it's tracking the full count, but only sees its own share of requests)
2. **Redis** — chinна, fast, in-memory data store — Docker container-ஆ start பண்ணோம் (initially standalone `docker run`, appuram `docker-compose.yml`-ல integrate பண்ணோம்)
3. **`auth/redis_rate_limiter.py`** create பண்ணோம் — same sliding-window logic (Phase 9), aana Redis **sorted sets** (`zadd`, `zremrangebyscore`, `zcard`) vaзhi state store பண்ணி — ella agent replicas-um **same shared counters**-ஐ dhaan check பண்ணும்
4. **Fail-open design pattern** implement பண்ணோம் — Redis temporarily unavailable-ஆ இருந்தா, agent requests-ஐ block பண்ணாம allow பண்ணும் (safe default, availability-ஐ முழுசா block பண்ணாம)
5. **`agent/agent_core.py`**-ல **ஒரே ஒரு line** change பண்ணோம் (`from auth.rate_limiter import rate_limiter` → `from auth.redis_rate_limiter import redis_rate_limiter as rate_limiter`) — alias vைச்சு baаki code touch பண்ணாம
6. **`docker-compose.yml`**-ல `redis` service add பண்ணோம், `agent` service-ஐ `depends_on: redis` + `REDIS_HOST=redis` (Docker Compose service name = hostname) vைச்சு connect பண்ணோம்
7. Full stack (Redis + Agent) `docker compose up` vaзhi run பண்ணி, end-to-end verify பண்ணோம்

**Concept Recap (Analogy):** In-memory rate limiter = "3 வேறு security guards, ஒவ்வொருவருக்கும் தனித்தனி notebook" — ஒருவருக்கு தெரிஞ்சது இன்னொருவருக்கு தெரியாது. Redis-backed rate limiter = "3 guards, ஒரே shared notebook" — யாராவது ஒருவர் entry பண்ணினாலும், மற்ற guards உடனே அதை பார்க்க முடியும்.

---

## 2. Errors Faced & How We Solved Them

### Error 1: `Bind for 0.0.0.0:6379 failed: port is already allocated`

**Root Cause:** Step 13.1-ல namма standalone-ஆ `docker run -d --name redis-agent -p 6379:6379 redis:7-alpine` vaзhi Redis-ஐ manually start பண்ணிருந்தோம். Appuram `docker-compose.yml`-ல **இன்னொரு** Redis service (`agent-redis`) define பண்ணி `docker compose up` run பண்ணும்போது, அதே port 6379-ஐ use பண்ண try பண்ணுது — aana port ஏற்கனவே old standalone container use பண்ணுтோ.

**Analogy:** Ella parking spot-ல ஏற்கனவே ஒரு car (old redis-agent container) parked பண்ணிருக்கு, இன்னொரு car (compose-oda redis) அதே spot-ல park பண்ண try பண்ணுтோ — முடியாது.

**Fix:**
```cmd
docker stop redis-agent
docker rm redis-agent
docker compose up
```

**📌 Future Reference:** ஒரு service-ஐ `docker-compose.yml`-ல add பண்ணின apparம், அதே service-ஐ manually (`docker run`) standalone-ஆ run பண்ணிருந்தா, அதை clean up பண்ணனும் — இல்லாட்டா port conflicts வரும்.

---

### Error 2: `ModuleNotFoundError: No module named 'redis'` (inside Docker container)

**Full Error:**
```
File "/app/agent/agent_core.py", line 17, in <module>
    from auth.redis_rate_limiter import redis_rate_limiter as rate_limiter
File "/app/auth/redis_rate_limiter.py", line 8, in <module>
    import redis
ModuleNotFoundError: No module named 'redis'
```

**Root Cause:** `pip install redis` local Windows machine-ல run பண்ணி, main `requirements.txt`-ல add aagியிருந்தது. Aana namма Dockerfile (Phase 11-ல `pywin32` issue-க்கு create பண்ண) **`requirements-docker.txt`** (separate, filtered file) use பண்ணுтோ — andha file-ல `redis` package **missing** aagியிருந்தது (namма adha update பண்ணவே இல்ல).

**Analogy:** Main shopping list-ல "Redis" add பண்ணிருக்கோம், aana kitchen use பண்ணுra shopping list வேறு ஒண்ணு — adhுல "Redis" இல்ல.

**Fix:**
`requirements-docker.txt`-ல add பண்ணோம்:
```
redis==5.0.1
```
Appuram rebuild பண்ணோம்:
```cmd
docker compose down
docker compose build
docker compose up
```

**📌 Future Reference:** New Python package எந்த *(pip install)* pண்ணும்போது, **rண்டு** requirements files-ஐயும் (`requirements.txt` AND `requirements-docker.txt`) update பண்ணனும் — namма Phase 11-ல introduce பண்ண dual-file pattern-ஐ maintain பண்ண idha ஒரு checklist item-ஆ vைத்திருக்கனும்.

---

## 3. Final Working Code

### `auth/redis_rate_limiter.py`

```python
"""
Redis-Backed Rate Limiter - Shared rate limiting state across multiple
agent replicas/pods.
Phase 13: Replaces the in-memory RateLimiter (Phase 9) for multi-instance
deployments, where each pod must see the SAME request counts.
"""

import redis
import os
import time


class RedisRateLimiter:
    """
    Same sliding-window logic as the in-memory version (Phase 9), but the
    counters live in Redis instead of a local Python dict - so every
    replica of the agent sees the same counts.
    """

    def __init__(self, max_requests: int = 10, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds

        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = int(os.getenv("REDIS_PORT", "6379"))

        self.client = redis.Redis(
            host=redis_host, port=redis_port, decode_responses=True,
            socket_connect_timeout=3, socket_timeout=3,
        )

    def check_and_record(self, api_key: str) -> bool:
        """
        Uses a Redis sorted set per API key, where the score is the
        request timestamp. Old entries are trimmed on every check.
        Returns True if allowed, False if the limit is exceeded.
        """
        redis_key = f"rate_limit:{api_key}"
        now = time.time()
        window_start = now - self.window_seconds

        try:
            pipe = self.client.pipeline()
            pipe.zremrangebyscore(redis_key, 0, window_start)
            pipe.zcard(redis_key)
            _, current_count = pipe.execute()

            if current_count >= self.max_requests:
                return False

            self.client.zadd(redis_key, {str(now): now})
            self.client.expire(redis_key, int(self.window_seconds) + 5)
            return True

        except redis.exceptions.RedisError as e:
            # Fail-open: if Redis is temporarily unavailable, allow the
            # request rather than blocking all traffic. Log this in
            # production so it can be monitored.
            print(f"[RateLimiter] Redis unavailable, allowing request: {e}")
            return True


redis_rate_limiter = RedisRateLimiter(max_requests=10, window_seconds=60.0)
```

### `agent/agent_core.py` — Import Change (One Line)

```python
# OLD (Phase 9, in-memory):
# from auth.rate_limiter import rate_limiter

# NEW (Phase 13, Redis-backed):
from auth.redis_rate_limiter import redis_rate_limiter as rate_limiter
```

*(All other code that calls `rate_limiter.check_and_record(api_key)` remains unchanged, thanks to the `as rate_limiter` alias.)*

### `docker-compose.yml` (Full File — Redis Service Added)

```yaml
version: "3.9"

services:
  redis:
    image: redis:7-alpine
    container_name: agent-redis
    ports:
      - "6379:6379"

  agent:
    build: .
    container_name: mcp-tool-agent
    depends_on:
      - redis
    env_file:
      - .env
    environment:
      - OLLAMA_HOST_OVERRIDE=http://host.docker.internal:11434
      - REDIS_HOST=redis
      - REDIS_PORT=6379
    ports:
      - "8000:8000"
    volumes:
      - ./data:/app/data
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

### `requirements-docker.txt` — Addition

```
redis==5.0.1
```

---

## 4. Final Working Commands (Reference)

```cmd
:: Install redis client library
pip install redis --prefer-binary
pip freeze > requirements.txt

:: Add redis==5.0.1 to requirements-docker.txt manually
notepad requirements-docker.txt

:: Create the Redis-backed rate limiter
type nul > auth\redis_rate_limiter.py
notepad auth\redis_rate_limiter.py

:: Update agent_core.py import (one line change)
notepad agent\agent_core.py

:: Update docker-compose.yml to add the redis service
notepad docker-compose.yml

:: Syntax check
python -m py_compile auth\redis_rate_limiter.py
python -m py_compile agent\agent_core.py

:: Clean up any standalone Redis container first (avoid port conflicts)
docker stop redis-agent
docker rm redis-agent

:: Build and run the full stack
docker compose down
docker compose build
docker compose up
```

---

## 5. Verified Output

```
agent-redis    | 1:M 20 Aug 2026 16:42:48.459 * Ready to accept connections tcp

mcp-tool-agent | {"asctime": "...", "message": "tool_call_success", "tool_name": "read_file", "server_name": "file-server", "duration_seconds": 0.069}
mcp-tool-agent | {"asctime": "...", "message": "request_completed"}
mcp-tool-agent | [Result for read_file]: Hello MCP World
mcp-tool-agent | Agent: The content of the file 'test.txt' is: Hello MCP World

mcp-tool-agent | {"asctime": "...", "message": "tool_call_success", "tool_name": "run_query", "server_name": "sql-server", "duration_seconds": 0.027}
mcp-tool-agent | [Result for run_query]: COUNT(*)
mcp-tool-agent | 3
mcp-tool-agent | Agent: There are 3 employees in the database.

mcp-tool-agent exited with code 0
```

✅ Confirmed: Redis and Agent containers run together via `docker compose up`, correctly networked (agent reaches Redis via the `redis` hostname), the rate limiter checks pass through Redis transparently (no visible errors, requests processed normally under the limit), and the full agent flow completes cleanly (`exited with code 0`).

---

## 6. Important Notes / Warnings for Future Reference

- ✅ **Fail-open vs fail-closed is a deliberate security/availability tradeoff.** Our `RedisRateLimiter` fails open (allows requests if Redis is down) to prioritize availability over strict rate limiting during Redis outages. For a system where rate limiting is a hard security requirement (not just abuse prevention), fail-closed (deny requests if Redis is unreachable) might be more appropriate — this is a judgment call to revisit based on the specific production risk profile.
- ✅ **Redis sorted sets (`ZADD`/`ZREMRANGEBYSCORE`/`ZCARD`) are a standard pattern for sliding-window rate limiting** — the score (timestamp) makes it easy to both add new entries and prune old ones efficiently, and `ZCARD` gives an O(1) count of requests currently in the window.
- ✅ **`self.client.expire(...)`** ensures Redis automatically cleans up keys for API keys that stop being used — without this, Redis memory would grow unbounded with stale rate-limit keys over time.
- ⚠️ **This phase implements Redis for shared rate-limiting state only** — it does not implement a full message-queue architecture (Kafka/RabbitMQ producer-consumer pattern) for distributing tool execution work across workers. That would be a larger architectural change, appropriate if/when the agent needs to process a queue of asynchronous background jobs rather than synchronous request/response tool calls.
- 📌 **Real proof of multi-replica correctness** would involve setting `replicas: 2+` in the Phase 12 Kubernetes deployment and hitting both pods with the same API key to confirm the shared limit (not per-pod limits) is enforced — this is a good next validation step if/when the project scales beyond a single replica in practice.
- 📌 **When adding any new Python dependency going forward**, remember to update **both** `requirements.txt` (for local Windows development) and `requirements-docker.txt` (for the Linux container) — this two-file pattern, introduced in Phase 11, needs consistent upkeep.

---

## 7. Next Phase

**Phase 14 (Final Phase):** GitHub Push + Complete Documentation — namма entire project-ஐ GitHub-க்கு push பண்ணுவோம். Repo name suggestions, GitHub "About" description + topics, full `README.md` (architecture diagram, features, tech stack, setup instructions, phase summary table), step-by-step git commands, and a final `.gitignore`/`.env` security verification — project-ஐ publicly shareable, portfolio-ready ஆக்குவோம்.
