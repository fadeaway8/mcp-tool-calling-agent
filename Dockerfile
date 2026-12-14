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