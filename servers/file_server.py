"""
File Server (Day 3 Hardened).

Restricts file access to a dedicated TOOL_DATA_ROOT directory, resolves real
paths (blocking symlinks pointing outside and sibling prefix bypasses),
blocks sensitive files such as .env, and enforces file extension and size limits.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

load_dotenv()

mcp_server = MCPServer("file-server")

DEFAULT_DATA_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "demo_data"))
ALLOWED_EXTENSIONS = {".md", ".txt", ".log", ".json", ".csv"}
BLOCKED_NAMES = {".env", ".env.local", ".env.example"}


def get_allowed_base_dir() -> str:
    raw = os.getenv("TOOL_DATA_ROOT") or DEFAULT_DATA_ROOT
    return os.path.realpath(os.path.abspath(raw))


def get_max_file_bytes() -> int:
    return int(os.getenv("FILE_MAX_BYTES", "262144"))


def _validate_target_path(file_path: str) -> tuple[str | None, str | None]:
    """Validates and resolves a requested path inside TOOL_DATA_ROOT."""
    if not file_path or not file_path.strip():
        return None, "Error: file_path must not be empty"

    base_dir = get_allowed_base_dir()
    if not os.path.exists(base_dir):
        return None, f"Error: Allowed data directory does not exist: '{base_dir}'"

    raw_candidate = os.path.join(base_dir, file_path)
    # Check raw path components for hidden/secret names before symlink resolution
    rel_parts = Path(file_path).parts
    for part in rel_parts:
        lower = part.lower()
        if lower in BLOCKED_NAMES or lower.startswith(".env"):
            return None, "Error: Access denied - secret or .env files cannot be read"

    resolved_path = os.path.realpath(raw_candidate)
    try:
        common = os.path.commonpath([base_dir, resolved_path])
    except ValueError:
        return None, "Error: Access denied - file path is outside the allowed data directory"

    if common != base_dir:
        return None, "Error: Access denied - file path is outside the allowed data directory"

    target_name = os.path.basename(resolved_path).lower()
    if target_name in BLOCKED_NAMES or target_name.startswith(".env"):
        return None, "Error: Access denied - secret or .env files cannot be read"

    if not os.path.exists(resolved_path):
        return None, f"Error: File not found at path '{file_path}'"

    if not os.path.isfile(resolved_path):
        return None, f"Error: '{file_path}' is a directory, not a file"

    ext = os.path.splitext(resolved_path)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return None, f"Error: Access denied - file type '{ext or '(none)'}' is not allowed"

    size = os.path.getsize(resolved_path)
    max_bytes = get_max_file_bytes()
    if size > max_bytes:
        return None, f"Error: File size ({size} bytes) exceeds maximum allowed ({max_bytes} bytes)"

    return resolved_path, None


@mcp_server.tool()
def list_files() -> str:
    """列出数据目录（TOOL_DATA_ROOT）中所有可读取的文件列表（如指标说明、日志文件）。Lists readable files in TOOL_DATA_ROOT."""
    base_dir = get_allowed_base_dir()
    if not os.path.exists(base_dir):
        return f"Error: Data directory '{base_dir}' does not exist."

    allowed_files: list[str] = []
    for root, _, files in os.walk(base_dir):
        for fname in sorted(files):
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, base_dir)
            resolved, err = _validate_target_path(rel)
            if resolved and not err:
                allowed_files.append(rel.replace("\\", "/"))

    if not allowed_files:
        return "No readable files found in data directory."
    return "\n".join(sorted(allowed_files))


@mcp_server.tool()
def read_file(file_path: str) -> str:
    """读取数据目录内的文本文件内容（如指标口径说明 metrics_spec.md、服务故障日志 service_errors.log）。Reads a UTF-8 text file in TOOL_DATA_ROOT."""
    try:
        resolved_path, err = _validate_target_path(file_path)
        if err or not resolved_path:
            return err or "Error: Invalid file path"

        with open(resolved_path, "r", encoding="utf-8") as f:
            return f.read()
    except PermissionError:
        return f"Error: Permission denied to read '{file_path}'"
    except UnicodeDecodeError:
        return f"Error: Could not decode file '{file_path}' as UTF-8 text"
    except Exception as e:
        return f"Error: Unexpected error while reading file - {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
