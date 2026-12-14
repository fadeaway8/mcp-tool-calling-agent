"""Unit tests for OpenAICompatibleClient (Day 1)."""

import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import httpx
import pytest

from agent.llm_client import LLMAPIError, LLMTimeoutError, OpenAICompatibleClient


async def test_chat_normal_response_and_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        body = {
            "id": "chatcmpl-1",
            "model": "qwen-plus",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "指标说明已读取。"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
        }
        return httpx.Response(200, json=body)

    transport = httpx.MockTransport(handler)
    async with OpenAICompatibleClient(
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="qwen-plus",
        transport=transport,
    ) as client:
        resp = await client.chat_completions([{"role": "user", "content": "hi"}])

    assert resp.content == "指标说明已读取。"
    assert resp.tool_calls == []
    assert resp.usage.prompt_tokens == 120
    assert resp.usage.completion_tokens == 30
    assert resp.usage.total_tokens == 150
    assert resp.model == "qwen-plus"


async def test_chat_tool_call_and_malformed_json_arguments():
    def handler(request: httpx.Request) -> httpx.Response:
        body = {
            "model": "qwen-plus",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "sql__run_query",
                                    "arguments": json.dumps({"sql_query": "SELECT 1"}),
                                },
                            },
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "calc__calculate",
                                    "arguments": "{bad json",
                                },
                            },
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
        }
        return httpx.Response(200, json=body)

    async with OpenAICompatibleClient(
        base_url="https://example.invalid/v1",
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    ) as client:
        resp = await client.chat_completions([{"role": "user", "content": "query"}])

    assert len(resp.tool_calls) == 2
    assert resp.tool_calls[0].id == "call_1"
    assert resp.tool_calls[0].name == "sql__run_query"
    assert resp.tool_calls[0].arguments == {"sql_query": "SELECT 1"}
    assert resp.tool_calls[0].parse_error is None

    assert resp.tool_calls[1].id == "call_2"
    assert resp.tool_calls[1].parse_error is not None


async def test_chat_http_error_and_timeout():
    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "rate limit"}})

    async with OpenAICompatibleClient(
        base_url="https://example.invalid/v1",
        api_key="test-key",
        transport=httpx.MockTransport(error_handler),
    ) as client:
        with pytest.raises(LLMAPIError) as exc_info:
            await client.chat_completions([{"role": "user", "content": "hi"}])
        assert exc_info.value.status_code == 429

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    async with OpenAICompatibleClient(
        base_url="https://example.invalid/v1",
        api_key="test-key",
        transport=httpx.MockTransport(timeout_handler),
    ) as client:
        with pytest.raises(LLMTimeoutError):
            await client.chat_completions([{"role": "user", "content": "hi"}])


async def test_embeddings_endpoint():
    seen_batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/embeddings")
        req_body = json.loads(request.content.decode("utf-8"))
        batch = req_body["input"]
        seen_batches.append(batch)
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": i, "embedding": [float(len(seen_batches)), float(i)]}
                    for i in reversed(range(len(batch)))
                ]
            },
        )

    async with OpenAICompatibleClient(
        base_url="https://example.invalid/v1",
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    ) as client:
        # 12 inputs should split into 10 + 2 batches (DashScope compatible-mode batch limit)
        vecs = await client.create_embeddings([f"t{i}" for i in range(12)])

    assert [len(b) for b in seen_batches] == [10, 2]
    assert len(vecs) == 12
    assert vecs[0] == [1.0, 0.0]
    assert vecs[11] == [2.0, 1.0]
