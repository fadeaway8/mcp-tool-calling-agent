"""
Async Mock MCP Server (Day 4 & Day 6).

Loads tool definitions from tests/fixtures/tool_catalog.json and registers each
tool with an async def handler (supporting non-blocking asyncio.sleep delays) so
concurrent tool calls over stdio execute truly concurrently.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "tool_catalog.json"

TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
}


def load_tool_catalog(catalog_path: str | Path | None = None) -> list[dict[str, Any]]:
    path = Path(catalog_path or os.getenv("MOCK_CATALOG_PATH") or DEFAULT_CATALOG_PATH)
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("tools", []))


def _build_async_handler(entry: dict[str, Any]):
    tool_name = entry["name"]
    default_delay_ms = int(entry.get("delay_ms") or 0)
    fixed_response = entry.get("response", f"{tool_name}: ok")
    params_spec: dict[str, dict[str, Any]] = entry.get("parameters", {})

    sig_params: list[inspect.Parameter] = []
    annotations: dict[str, Any] = {"return": str}
    for param_name, spec in params_spec.items():
        py_type = TYPE_MAP.get(spec.get("type", "string"), str)
        is_required = bool(spec.get("required", False))
        if is_required:
            annotations[param_name] = py_type
            default = inspect.Parameter.empty
            ann = py_type
        elif param_name == "delay_ms":
            annotations[param_name] = py_type
            default = default_delay_ms
            ann = py_type
        else:
            ann = Optional[py_type]
            annotations[param_name] = ann
            default = None
        sig_params.append(
            inspect.Parameter(
                name=param_name,
                kind=inspect.Parameter.KEYWORD_ONLY,
                default=default,
                annotation=ann,
            )
        )

    async def _handler(**kwargs: Any) -> str:
        delay_ms = int(kwargs.get("delay_ms") if kwargs.get("delay_ms") not in (None, "") else default_delay_ms)
        if delay_ms > 0:
            await asyncio.sleep(delay_ms / 1000.0)
        if kwargs.get("force_error"):
            return f"Error: Simulated tool error in {tool_name}"
        kv_summary = ", ".join(f"{k}={v}" for k, v in kwargs.items() if v not in ("", None))
        return f"{fixed_response} ({kv_summary})" if kv_summary else str(fixed_response)

    _handler.__name__ = tool_name
    _handler.__doc__ = entry.get("description", "")
    _handler.__annotations__ = annotations
    _handler.__signature__ = inspect.Signature(parameters=sig_params, return_annotation=str)  # type: ignore[attr-defined]
    return _handler


def create_mock_server(catalog_path: str | Path | None = None) -> MCPServer:
    server = MCPServer("mock-server")
    for entry in load_tool_catalog(catalog_path):
        server.add_tool(
            _build_async_handler(entry),
            name=entry["name"],
            description=entry.get("description", ""),
        )
    return server


mcp_server = create_mock_server()


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
