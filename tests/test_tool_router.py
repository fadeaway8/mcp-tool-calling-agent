"""Unit tests for permission-aware ToolRouter (Day 4)."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agent.tool_registry import ToolRegistry
from agent.tool_router import ToolRouter, detect_insufficiency_signal, local_char_ngram_embed
from auth.auth_manager import AuthManager
from servers.mock_server import load_tool_catalog


def _build_full_registry_and_auth():
    registry = ToolRegistry()
    auth = AuthManager()

    registry.register_tool(
        "file-server",
        "read_file",
        "读取指标说明、故障日志和文本文件内容",
        {"type": "object", "properties": {"file_path": {"type": "string"}}, "required": ["file_path"]},
        read_only=True,
    )
    registry.register_tool(
        "sql-server",
        "run_query",
        "执行只读 SQL 查询数据库请求量与错误数统计",
        {"type": "object", "properties": {"sql_query": {"type": "string"}}, "required": ["sql_query"]},
        read_only=True,
    )
    registry.register_tool(
        "python-server",
        "calculate",
        "数学计算工具：计算错误率、差值、比例与百分比",
        {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        read_only=True,
    )

    for entry in load_tool_catalog():
        props = {
            k: {"type": v.get("type", "string")}
            for k, v in entry.get("parameters", {}).items()
        }
        req = [k for k, v in entry.get("parameters", {}).items() if v.get("required")]
        spec = registry.register_tool(
            "mock-server",
            entry["name"],
            entry["description"],
            {"type": "object", "properties": props, "required": req},
            read_only=bool(entry.get("read_only", True)),
            allowed_roles=tuple(entry.get("roles", ["developer", "admin"])),
        )
        auth.register_tool_permissions(spec.unified_name, spec.allowed_roles)

    return registry, auth


async def test_permission_filtering_never_leaks_unauthorized_tools(tmp_path):
    registry, auth = _build_full_registry_and_auth()
    router = ToolRouter(
        registry=registry,
        auth_manager=auth,
        embed_fn=local_char_ngram_embed,
        cache_dir=tmp_path,
    )

    # Viewer asks about rollback / invoices / SQL -> none of those may appear in candidates
    decision = await router.route(
        role="viewer",
        mode="topk",
        user_message="回滚服务并查询云资源账单和数据库 SQL 错误率",
    )
    assert len(decision.candidate_tools) <= 5
    for name in decision.candidate_tools:
        assert auth.is_authorized("viewer", name), f"Unauthorized tool leaked to viewer: {name}"


async def test_chinese_query_recall_and_adaptive_expansion(tmp_path):
    registry, auth = _build_full_registry_and_auth()
    router = ToolRouter(
        registry=registry,
        auth_manager=auth,
        embed_fn=local_char_ngram_embed,
        cache_dir=tmp_path,
        initial_k=5,
        expanded_k=10,
    )

    d_topk = await router.route(
        role="developer",
        mode="topk",
        user_message="读取指标说明并查询数据库计算错误率差值",
    )
    assert len(d_topk.candidate_tools) == 5
    # Core relevant tools should appear in top candidates
    assert any(t in d_topk.candidate_tools for t in ("file__read_file", "sql__run_query", "calc__calculate"))

    d_expanded = await router.route(
        role="developer",
        mode="adaptive",
        user_message="读取指标说明并查询数据库计算错误率差值",
        expanded=True,
    )
    assert d_expanded.expanded is True
    assert len(d_expanded.candidate_tools) == 10
    assert set(d_topk.candidate_tools).issubset(set(d_expanded.candidate_tools))


def test_insufficiency_signal_detection():
    assert detect_insufficiency_signal(out_of_candidate_error=True) == "out_of_candidate_tool_call"
    assert detect_insufficiency_signal(assistant_text="当前缺少所需工具，无法查询") == "explicit_insufficiency_text"
    assert detect_insufficiency_signal(assistant_text="好的，已完成任务。") is None


async def test_duplicate_local_names_across_servers_routed_independently(tmp_path):
    registry = ToolRegistry(server_prefixes={"srv-a": "a", "srv-b": "b"})
    auth = AuthManager()
    schema = {"type": "object", "properties": {}}
    s1 = registry.register_tool("srv-a", "ping", "检查集群 A 缓存健康状态", schema, read_only=True)
    s2 = registry.register_tool("srv-b", "ping", "检查集群 B 数据库健康状态", schema, read_only=True)
    auth.register_tool_permissions(s1.unified_name, ["developer"])
    auth.register_tool_permissions(s2.unified_name, ["developer"])

    router = ToolRouter(registry=registry, auth_manager=auth, embed_fn=local_char_ngram_embed, cache_dir=tmp_path)
    decision = await router.route(role="developer", mode="all", user_message="ping")
    assert set(decision.candidate_tools) == {"a__ping", "b__ping"}
