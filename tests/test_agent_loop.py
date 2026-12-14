"""Unit tests for budgeted multi-turn agent loop (Day 2)."""

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agent.agent_core import AgentBudget, run_agent_loop
from agent.executor import ToolExecutor
from agent.llm_client import LLMResponse, ParsedToolCall, TokenUsage
from agent.tool_registry import ToolRegistry
from agent.tool_router import ToolRouter, local_char_ngram_embed
from auth.auth_manager import AuthManager
from observability.metrics import TOOL_CALL_COUNTER


class ScriptedLLM:
    def __init__(self, responses: list[LLMResponse]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def chat_completions(self, messages, tools=None, temperature=0.0):
        self.calls.append({"messages": list(messages), "tools": tools})
        if not self._responses:
            raise RuntimeError("No scripted responses left")
        return self._responses.pop(0)


def _mk_resp(content: str = "", tool_calls: list[ParsedToolCall] | None = None, in_tok: int = 40, out_tok: int = 15) -> LLMResponse:
    calls = tool_calls or []
    raw_tc = [
        {
            "id": tc.id,
            "type": "function",
            "function": {"name": tc.name, "arguments": tc.raw_arguments},
        }
        for tc in calls
    ]
    raw_msg = {"role": "assistant", "content": content}
    if raw_tc:
        raw_msg["tool_calls"] = raw_tc
    return LLMResponse(
        content=content,
        tool_calls=calls,
        raw_message=raw_msg,
        usage=TokenUsage(prompt_tokens=in_tok, completion_tokens=out_tok, total_tokens=in_tok + out_tok),
        model="scripted-qwen",
    )


def _setup_env(call_fn):
    registry = ToolRegistry()
    registry.register_tool(
        "sql-server",
        "run_query",
        "Execute SQL query",
        {"type": "object", "properties": {"sql_query": {"type": "string"}}, "required": ["sql_query"]},
        read_only=True,
    )
    registry.register_tool(
        "python-server",
        "calculate",
        "Calculate math expression",
        {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        read_only=True,
    )
    registry.register_tool(
        "github-server",
        "create_github_issue",
        "Create GitHub issue",
        {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
        read_only=False,
    )
    auth = AuthManager()
    executor = ToolExecutor(
        registry=registry,
        auth_manager=auth,
        sessions={"sql-server": object(), "python-server": object(), "github-server": object()},
        call_fn=call_fn,
    )
    router = ToolRouter(registry=registry, auth_manager=auth, embed_fn=local_char_ngram_embed)
    return registry, auth, executor, router


async def test_multi_turn_sql_then_calculate_and_usage():
    async def fake_call(session, local_name, args):
        if local_name == "run_query":
            return "total_requests | error_count\n25000 | 375"
        if local_name == "calculate":
            return "1.5"
        return "ok"

    registry, auth, executor, router = _setup_env(fake_call)
    llm = ScriptedLLM(
        [
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_1",
                        name="sql__run_query",
                        raw_arguments=json.dumps({"sql_query": "SELECT 25000, 375"}),
                        arguments={"sql_query": "SELECT 25000, 375"},
                    )
                ],
                in_tok=100,
                out_tok=20,
            ),
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_2",
                        name="calc__calculate",
                        raw_arguments=json.dumps({"expression": "(375 / 25000) * 100"}),
                        arguments={"expression": "(375 / 25000) * 100"},
                    )
                ],
                in_tok=150,
                out_tok=25,
            ),
            _mk_resp(content="错误率为 1.50%", in_tok=180, out_tok=15),
        ]
    )

    res = await run_agent_loop(
        user_message="计算错误率",
        role="developer",
        llm_client=llm,
        registry=registry,
        auth_manager=auth,
        executor=executor,
        router=router,
        routing_mode="all",
    )

    assert res.status == "completed"
    assert res.steps == 3
    assert res.tool_calls_count == 2
    assert res.usage == {"prompt_tokens": 430, "completion_tokens": 60, "total_tokens": 490}
    assert "1.50%" in res.answer
    # Verify tool_call_id propagated in messages sent to LLM on turn 2 & 3
    turn2_msgs = llm.calls[1]["messages"]
    assert any(m.get("role") == "tool" and m.get("tool_call_id") == "tc_1" for m in turn2_msgs)


async def test_sql_error_feedback_triggers_model_self_correction():
    async def fake_call(session, local_name, args):
        if "bad_col" in args["sql_query"]:
            return "Error: SQL error - no such column: bad_col"
        return "error_count\n250"

    registry, auth, executor, router = _setup_env(fake_call)
    llm = ScriptedLLM(
        [
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_bad",
                        name="sql__run_query",
                        raw_arguments=json.dumps({"sql_query": "SELECT bad_col FROM request_logs"}),
                        arguments={"sql_query": "SELECT bad_col FROM request_logs"},
                    )
                ]
            ),
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_fix",
                        name="sql__run_query",
                        raw_arguments=json.dumps({"sql_query": "SELECT error_count FROM request_logs"}),
                        arguments={"sql_query": "SELECT error_count FROM request_logs"},
                    )
                ]
            ),
            _mk_resp(content="修正查询后结果为 250"),
        ]
    )

    res = await run_agent_loop(
        user_message="查询错误数",
        role="developer",
        llm_client=llm,
        registry=registry,
        auth_manager=auth,
        executor=executor,
        router=router,
        routing_mode="all",
    )

    assert res.status == "completed"
    assert res.tool_trace[0]["ok"] is False
    assert res.tool_trace[0]["error_category"] == "business_error"
    assert res.tool_trace[1]["ok"] is True


async def test_unknown_and_unauthorized_tools_blocked_without_success_metric():
    async def fake_call(session, local_name, args):
        return "should_not_run"

    registry, auth, executor, router = _setup_env(fake_call)
    before_success = TOOL_CALL_COUNTER.labels(tool_name="github__create_github_issue", outcome="success")._value.get()

    llm = ScriptedLLM(
        [
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_unk",
                        name="magic__do_anything",
                        raw_arguments="{}",
                        arguments={},
                    ),
                    ParsedToolCall(
                        id="tc_unauth",
                        name="github__create_github_issue",
                        raw_arguments=json.dumps({"title": "forbidden"}),
                        arguments={"title": "forbidden"},
                    ),
                ]
            ),
            _mk_resp(content="操作被拒绝：缺少对应工具或权限。"),
        ]
    )

    res = await run_agent_loop(
        user_message="创建 issue",
        role="developer",
        llm_client=llm,
        registry=registry,
        auth_manager=auth,
        executor=executor,
        router=router,
        routing_mode="all",
    )

    after_success = TOOL_CALL_COUNTER.labels(tool_name="github__create_github_issue", outcome="success")._value.get()
    assert after_success == before_success
    assert res.tool_trace[0]["error_category"] == "unknown_tool"
    assert res.tool_trace[1]["error_category"] == "auth_denied"


async def test_budget_exhaustion_exits_cleanly():
    async def fake_call(session, local_name, args):
        return "1"

    registry, auth, executor, router = _setup_env(fake_call)
    # Two step calls exhaust max_steps=2
    llm = ScriptedLLM(
        [
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_1",
                        name="calc__calculate",
                        raw_arguments=json.dumps({"expression": "1+1"}),
                        arguments={"expression": "1+1"},
                    )
                ]
            ),
            _mk_resp(
                tool_calls=[
                    ParsedToolCall(
                        id="tc_2",
                        name="calc__calculate",
                        raw_arguments=json.dumps({"expression": "2+2"}),
                        arguments={"expression": "2+2"},
                    )
                ]
            ),
        ]
    )

    res = await run_agent_loop(
        user_message="循环计算",
        role="developer",
        llm_client=llm,
        registry=registry,
        auth_manager=auth,
        executor=executor,
        router=router,
        routing_mode="all",
        budget=AgentBudget(max_steps=2, max_tool_calls=12, max_duration_seconds=60.0),
    )

    assert res.status == "budget_exhausted_steps"
    assert res.steps == 2
