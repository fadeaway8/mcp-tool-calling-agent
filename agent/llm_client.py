"""
OpenAI-Compatible LLM & Embedding Client (Day 1 / Day 4).

Reuses httpx.AsyncClient to call OpenAI-compatible /chat/completions and
/embeddings endpoints, returning normalized messages, tool calls, and token usage.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()


class LLMClientError(Exception):
    """Base error for LLM client failures."""


class LLMTimeoutError(LLMClientError):
    """Raised when an LLM or embedding request times out."""


class LLMAPIError(LLMClientError):
    """Raised when the upstream OpenAI-compatible API returns an error status or invalid payload."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.total_tokens += other.total_tokens

    def to_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass
class ParsedToolCall:
    id: str
    name: str
    raw_arguments: str
    arguments: dict[str, Any] = field(default_factory=dict)
    parse_error: str | None = None


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ParsedToolCall]
    raw_message: dict[str, Any]
    usage: TokenUsage
    model: str
    finish_reason: str | None = None


def _parse_tool_arguments(raw_args: Any) -> tuple[dict[str, Any], str, str | None]:
    if isinstance(raw_args, dict):
        return raw_args, json.dumps(raw_args, ensure_ascii=False), None
    if raw_args is None or raw_args == "":
        return {}, "{}", None
    raw_str = str(raw_args)
    try:
        parsed = json.loads(raw_str)
        if not isinstance(parsed, dict):
            return {}, raw_str, f"Tool arguments must decode to a JSON object, got {type(parsed).__name__}"
        return parsed, raw_str, None
    except json.JSONDecodeError as e:
        return {}, raw_str, f"Invalid JSON arguments: {e.msg} (pos {e.pos})"


class OpenAICompatibleClient:
    """Async OpenAI-compatible client built on httpx."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        embedding_base_url: str | None = None,
        embedding_api_key: str | None = None,
        embedding_model: str | None = None,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (base_url or os.getenv("LLM_BASE_URL") or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL") or "qwen-plus"

        self.embedding_base_url = (
            embedding_base_url or os.getenv("EMBEDDING_BASE_URL") or self.base_url
        ).rstrip("/")
        self.embedding_api_key = (
            embedding_api_key if embedding_api_key is not None else (os.getenv("EMBEDDING_API_KEY") or self.api_key)
        )
        self.embedding_model = embedding_model or os.getenv("EMBEDDING_MODEL") or "text-embedding-v3"
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else os.getenv("LLM_TIMEOUT_SECONDS", "60")
        )
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            kwargs: dict[str, Any] = {"timeout": httpx.Timeout(self.timeout_seconds)}
            if self._transport is not None:
                kwargs["transport"] = self._transport
            self._client = httpx.AsyncClient(**kwargs)
        return self._client

    async def close(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> "OpenAICompatibleClient":
        await self._get_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    def _headers(self, api_key: str) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    async def chat_completions(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if not self.api_key:
            raise LLMAPIError("LLM_API_KEY is not configured.")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        url = f"{self.base_url}/chat/completions"
        client = await self._get_client()

        try:
            response = await client.post(url, headers=self._headers(self.api_key), json=payload)
        except httpx.TimeoutException as e:
            raise LLMTimeoutError(f"LLM request timed out after {self.timeout_seconds}s: {e}") from e
        except httpx.HTTPError as e:
            raise LLMAPIError(f"HTTP error calling LLM endpoint: {e}") from e

        if response.status_code >= 400:
            raise LLMAPIError(
                f"LLM endpoint returned HTTP {response.status_code}: {response.text[:500]}",
                status_code=response.status_code,
            )

        try:
            data = response.json()
        except ValueError as e:
            raise LLMAPIError(f"Invalid JSON returned by LLM endpoint: {e}") from e

        choices = data.get("choices")
        if not choices or not isinstance(choices, list):
            raise LLMAPIError(f"Unexpected LLM response format (missing choices): {data}")

        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        raw_tool_calls = message.get("tool_calls") or []

        parsed_calls: list[ParsedToolCall] = []
        for idx, tc in enumerate(raw_tool_calls):
            fn = tc.get("function") or {}
            tc_id = tc.get("id") or f"call_{idx}"
            tc_name = fn.get("name") or ""
            args_dict, raw_args_str, parse_err = _parse_tool_arguments(fn.get("arguments"))
            parsed_calls.append(
                ParsedToolCall(
                    id=tc_id,
                    name=tc_name,
                    raw_arguments=raw_args_str,
                    arguments=args_dict,
                    parse_error=parse_err,
                )
            )

        raw_message: dict[str, Any] = {
            "role": message.get("role", "assistant"),
            "content": content,
        }
        if raw_tool_calls:
            raw_message["tool_calls"] = raw_tool_calls

        usage_dict = data.get("usage") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_dict.get("prompt_tokens") or 0),
            completion_tokens=int(usage_dict.get("completion_tokens") or 0),
            total_tokens=int(
                usage_dict.get("total_tokens")
                or (int(usage_dict.get("prompt_tokens") or 0) + int(usage_dict.get("completion_tokens") or 0))
            ),
        )

        return LLMResponse(
            content=content,
            tool_calls=parsed_calls,
            raw_message=raw_message,
            usage=usage,
            model=data.get("model") or self.model,
            finish_reason=choice.get("finish_reason"),
        )

    async def create_embeddings(self, texts: list[str], batch_size: int = 10) -> list[list[float]]:
        if not texts:
            return []
        if not self.embedding_api_key:
            raise LLMAPIError("EMBEDDING_API_KEY / LLM_API_KEY is not configured.")

        url = f"{self.embedding_base_url}/embeddings"
        client = await self._get_client()
        step = max(1, int(batch_size))
        all_vectors: list[list[float]] = []

        for start in range(0, len(texts), step):
            batch = texts[start : start + step]
            payload = {"model": self.embedding_model, "input": batch}

            try:
                response = await client.post(url, headers=self._headers(self.embedding_api_key), json=payload)
            except httpx.TimeoutException as e:
                raise LLMTimeoutError(f"Embedding request timed out after {self.timeout_seconds}s: {e}") from e
            except httpx.HTTPError as e:
                raise LLMAPIError(f"HTTP error calling embedding endpoint: {e}") from e

            if response.status_code >= 400:
                raise LLMAPIError(
                    f"Embedding endpoint returned HTTP {response.status_code}: {response.text[:500]}",
                    status_code=response.status_code,
                )

            try:
                data = response.json()
            except ValueError as e:
                raise LLMAPIError(f"Invalid JSON returned by embedding endpoint: {e}") from e

            items = data.get("data")
            if not items or not isinstance(items, list):
                raise LLMAPIError(f"Unexpected embedding response format: {data}")

            sorted_items = sorted(items, key=lambda x: x.get("index", 0))
            all_vectors.extend(list(map(float, item["embedding"])) for item in sorted_items)

        return all_vectors
