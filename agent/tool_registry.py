"""
Tool Registry (Day 2 & Day 4).

Manages unified tool names (<server_prefix>__<local_name>), JSON schemas,
server ownership, read-only retry metadata, argument validation, and
embedding vector caching.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import jsonschema


DEFAULT_SERVER_PREFIXES: dict[str, str] = {
    "file-server": "file",
    "sql-server": "sql",
    "python-server": "calc",
    "github-server": "github",
    "mock-server": "mock",
}

DEFAULT_READ_ONLY_TOOLS: set[str] = {
    "file__read_file",
    "file__list_files",
    "sql__run_query",
    "sql__get_schema",
    "calc__calculate",
    "github__get_repo_info",
}


class UnknownToolError(KeyError):
    """Raised when a tool name does not exist in the registry."""


class DuplicateToolError(ValueError):
    """Raised when a unified tool ID is registered twice."""


class ToolValidationError(ValueError):
    """Raised when tool arguments fail JSON Schema validation."""


@dataclass
class ToolSpec:
    unified_name: str
    local_name: str
    server_name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool = True
    allowed_roles: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.unified_name,
                "description": self.description,
                "parameters": self.input_schema or {"type": "object", "properties": {}},
            },
        }

    def embedding_text(self) -> str:
        props = (self.input_schema or {}).get("properties", {})
        param_names = ", ".join(props.keys())
        clean_desc = " ".join((self.description or "").split())
        return f"{self.unified_name}: {clean_desc} (params: {param_names})"


def _extract_schema(mcp_tool: Any) -> dict[str, Any]:
    if isinstance(mcp_tool, dict):
        schema = mcp_tool.get("input_schema") or mcp_tool.get("inputSchema") or {}
    else:
        schema = getattr(mcp_tool, "input_schema", None) or getattr(mcp_tool, "inputSchema", None) or {}
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    normalized = dict(schema)
    normalized.setdefault("type", "object")
    normalized.setdefault("properties", {})
    return normalized


def _server_prefix(server_name: str, prefixes: dict[str, str] | None = None) -> str:
    mapping = prefixes or DEFAULT_SERVER_PREFIXES
    if server_name in mapping:
        return mapping[server_name]
    cleaned = server_name.replace("-server", "").replace("-", "_").strip("_")
    return cleaned or "tool"


class ToolRegistry:
    """Central registry for tools discovered from one or more MCP servers."""

    def __init__(self, server_prefixes: dict[str, str] | None = None):
        self.server_prefixes = dict(server_prefixes or DEFAULT_SERVER_PREFIXES)
        self._tools: dict[str, ToolSpec] = {}
        self._local_index: dict[str, list[str]] = {}
        self._embedding_cache: dict[str, list[float]] = {}
        self._embedding_model_id: str | None = None
        self._catalog_hash: str | None = None

    def register_tool(
        self,
        server_name: str,
        local_name: str,
        description: str,
        input_schema: dict[str, Any],
        *,
        prefix: str | None = None,
        read_only: bool | None = None,
        allowed_roles: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
        allow_overwrite: bool = False,
    ) -> ToolSpec:
        resolved_prefix = prefix or _server_prefix(server_name, self.server_prefixes)
        unified_name = f"{resolved_prefix}__{local_name}"

        if unified_name in self._tools and not allow_overwrite:
            raise DuplicateToolError(f"Tool '{unified_name}' is already registered.")

        is_read_only = (
            read_only
            if read_only is not None
            else (unified_name in DEFAULT_READ_ONLY_TOOLS)
        )
        spec = ToolSpec(
            unified_name=unified_name,
            local_name=local_name,
            server_name=server_name,
            description=(description or "").strip(),
            input_schema=input_schema or {"type": "object", "properties": {}},
            read_only=is_read_only,
            allowed_roles=allowed_roles,
            metadata=dict(metadata or {}),
        )
        self._tools[unified_name] = spec
        self._local_index.setdefault(local_name, [])
        if unified_name not in self._local_index[local_name]:
            self._local_index[local_name].append(unified_name)
        self._catalog_hash = None
        return spec

    def register_mcp_tools(
        self,
        server_name: str,
        mcp_tools: list[Any],
        *,
        read_only_overrides: dict[str, bool] | None = None,
        role_overrides: dict[str, tuple[str, ...]] | None = None,
    ) -> list[ToolSpec]:
        registered: list[ToolSpec] = []
        for tool in mcp_tools:
            local_name = tool["name"] if isinstance(tool, dict) else tool.name
            description = (tool.get("description") if isinstance(tool, dict) else getattr(tool, "description", "")) or ""
            schema = _extract_schema(tool)
            ro = read_only_overrides.get(local_name) if read_only_overrides else None
            roles = role_overrides.get(local_name, ()) if role_overrides else ()
            spec = self.register_tool(
                server_name=server_name,
                local_name=local_name,
                description=description,
                input_schema=schema,
                read_only=ro,
                allowed_roles=roles,
            )
            registered.append(spec)
        return registered

    def get(self, unified_name: str) -> ToolSpec:
        if unified_name not in self._tools:
            raise UnknownToolError(f"Unknown tool '{unified_name}'.")
        return self._tools[unified_name]

    def has_tool(self, unified_name: str) -> bool:
        return unified_name in self._tools

    def resolve_local_name(self, local_name: str) -> list[ToolSpec]:
        """Returns all registered tools sharing a local name across servers."""
        return [self._tools[name] for name in self._local_index.get(local_name, [])]

    def list_tools(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def to_openai_tools(self, tool_names: list[str] | None = None) -> list[dict[str, Any]]:
        if tool_names is None:
            specs = self.list_tools()
        else:
            specs = [self.get(name) for name in tool_names]
        return [spec.to_openai_tool() for spec in specs]

    def validate_arguments(self, unified_name: str, arguments: dict[str, Any]) -> None:
        spec = self.get(unified_name)
        if not isinstance(arguments, dict):
            raise ToolValidationError(
                f"Arguments for '{unified_name}' must be a JSON object, got {type(arguments).__name__}."
            )
        try:
            jsonschema.validate(instance=arguments, schema=spec.input_schema)
        except jsonschema.ValidationError as e:
            raise ToolValidationError(
                f"Invalid arguments for '{unified_name}': {e.message}"
            ) from e

    def catalog_signature(self) -> str:
        if self._catalog_hash is None:
            payload = [
                {
                    "name": spec.unified_name,
                    "description": spec.description,
                    "schema": spec.input_schema,
                }
                for spec in sorted(self._tools.values(), key=lambda s: s.unified_name)
            ]
            raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            self._catalog_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return self._catalog_hash

    async def ensure_embeddings(
        self,
        embed_fn: Callable[[list[str]], Awaitable[list[list[float]]]],
        model_id: str,
        cache_dir: str | Path | None = None,
    ) -> dict[str, list[float]]:
        """Computes or loads cached embeddings for all registered tools."""
        sig = self.catalog_signature()
        if (
            self._embedding_model_id == model_id
            and len(self._embedding_cache) == len(self._tools)
            and all(name in self._embedding_cache for name in self._tools)
        ):
            return self._embedding_cache

        cache_path: Path | None = None
        if cache_dir is not None:
            safe_model = model_id.replace("/", "_").replace(":", "_")
            cache_path = Path(cache_dir) / f"tool_embeddings_{safe_model}_{sig}.json"
            if cache_path.exists():
                try:
                    cached = json.loads(cache_path.read_text(encoding="utf-8"))
                    vectors = cached.get("vectors", {})
                    if all(name in vectors for name in self._tools):
                        self._embedding_cache = {k: list(map(float, v)) for k, v in vectors.items()}
                        self._embedding_model_id = model_id
                        return self._embedding_cache
                except (OSError, ValueError, TypeError):
                    pass

        ordered_specs = self.list_tools()
        if not ordered_specs:
            self._embedding_cache = {}
            self._embedding_model_id = model_id
            return self._embedding_cache

        texts = [spec.embedding_text() for spec in ordered_specs]
        vectors_list = await embed_fn(texts)
        if len(vectors_list) != len(ordered_specs):
            raise ValueError(
                f"Expected {len(ordered_specs)} embeddings, got {len(vectors_list)}"
            )

        self._embedding_cache = {
            spec.unified_name: list(map(float, vec))
            for spec, vec in zip(ordered_specs, vectors_list)
        }
        self._embedding_model_id = model_id

        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps(
                    {
                        "model_id": model_id,
                        "catalog_signature": sig,
                        "vectors": self._embedding_cache,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        return self._embedding_cache
