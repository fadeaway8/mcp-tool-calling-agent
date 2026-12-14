"""Unit tests for ToolRegistry (Day 2 & Day 4)."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from agent.tool_registry import (
    DuplicateToolError,
    ToolRegistry,
    ToolValidationError,
    UnknownToolError,
)


def test_cross_server_duplicate_local_names_are_disambiguated():
    registry = ToolRegistry(server_prefixes={"alpha-server": "alpha", "beta-server": "beta"})
    schema = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}

    spec_a = registry.register_tool("alpha-server", "fetch_status", "Fetch from alpha", schema)
    spec_b = registry.register_tool("beta-server", "fetch_status", "Fetch from beta", schema)

    assert spec_a.unified_name == "alpha__fetch_status"
    assert spec_b.unified_name == "beta__fetch_status"
    resolved = registry.resolve_local_name("fetch_status")
    assert {s.unified_name for s in resolved} == {"alpha__fetch_status", "beta__fetch_status"}


def test_duplicate_unified_tool_raises_error():
    registry = ToolRegistry()
    schema = {"type": "object", "properties": {}}
    registry.register_tool("sql-server", "run_query", "Run SQL", schema)
    with pytest.raises(DuplicateToolError):
        registry.register_tool("sql-server", "run_query", "Duplicate", schema)


def test_unknown_tool_and_schema_validation():
    registry = ToolRegistry()
    registry.register_tool(
        "sql-server",
        "run_query",
        "Run SQL",
        {
            "type": "object",
            "properties": {"sql_query": {"type": "string"}},
            "required": ["sql_query"],
            "additionalProperties": False,
        },
    )

    with pytest.raises(UnknownToolError):
        registry.get("nonexistent__tool")

    registry.validate_arguments("sql__run_query", {"sql_query": "SELECT 1"})

    with pytest.raises(ToolValidationError):
        registry.validate_arguments("sql__run_query", {})

    with pytest.raises(ToolValidationError):
        registry.validate_arguments("sql__run_query", {"sql_query": 123})


async def test_embedding_disk_cache_reused(tmp_path):
    registry = ToolRegistry()
    registry.register_tool(
        "file-server",
        "read_file",
        "Read file",
        {"type": "object", "properties": {"file_path": {"type": "string"}}},
    )
    calls = {"n": 0}

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        calls["n"] += 1
        return [[1.0, 0.5] for _ in texts]

    vecs1 = await registry.ensure_embeddings(fake_embed, model_id="test-emb-v1", cache_dir=tmp_path)
    assert calls["n"] == 1
    assert "file__read_file" in vecs1

    # New registry instance reading from same cache directory should NOT invoke embed_fn
    registry2 = ToolRegistry()
    registry2.register_tool(
        "file-server",
        "read_file",
        "Read file",
        {"type": "object", "properties": {"file_path": {"type": "string"}}},
    )
    vecs2 = await registry2.ensure_embeddings(fake_embed, model_id="test-emb-v1", cache_dir=tmp_path)
    assert calls["n"] == 1
    assert vecs2 == vecs1
