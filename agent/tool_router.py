"""
Permission-Aware Dynamic Tool Router (Day 4).

Supports three routing modes under identical RBAC permissions:
- all: inject every tool permitted for the caller's role
- topk: inject top-k (default 5) permitted tools via cached embeddings
- adaptive: start at top-k (5) and expand to expanded-k (10) once upon explicit
  retrieval-insufficiency signals (out-of-candidate call, capability gap text,
  or empty-call inability).
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from agent.tool_registry import ToolRegistry, ToolSpec
from auth.auth_manager import AuthManager

ROUTING_MODES = ("all", "topk", "adaptive")

INSUFFICIENCY_PATTERNS = (
    re.compile(r"(缺少|缺乏|没有找到|未找到|找不到|没有可用).{0,8}(工具|权限|接口|tool)", re.IGNORECASE),
    re.compile(r"(insufficient|missing|no\s+suitable|need\s+more|unavailable)\s+tools?", re.IGNORECASE),
    re.compile(r"cannot\s+complete.+without.+tool", re.IGNORECASE),
)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


async def local_char_ngram_embed(texts: list[str], dim: int = 256) -> list[list[float]]:
    """
    Deterministic offline character-ngram + word embedding for Chinese/English
    zero-API tests and fallback when EMBEDDING_PROVIDER=local_char.
    """
    vectors: list[list[float]] = []
    for text in texts:
        vec = [0.0] * dim
        normalized = text.lower().strip()
        # Unigrams + bigrams + trigrams handle Chinese and English identifiers cleanly
        tokens: list[str] = []
        tokens.extend(re.findall(r"[a-z0-9_]+", normalized))
        compact = re.sub(r"\s+", "", normalized)
        for n in (1, 2, 3):
            for i in range(max(0, len(compact) - n + 1)):
                tokens.append(compact[i : i + n])
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        vectors.append(vec)
    return vectors


@dataclass
class RoutingDecision:
    mode: str
    role: str
    candidate_tools: list[str]
    retrieval_latency_ms: float
    embedding_model: str
    k_used: int
    expanded: bool
    scores: dict[str, float] = field(default_factory=dict)


def detect_insufficiency_signal(
    *,
    out_of_candidate_error: bool = False,
    assistant_text: str = "",
    no_tool_calls: bool = False,
    tool_error_categories: list[str] | None = None,
) -> str | None:
    """
    Explicitly detects retrieval insufficiency signals for adaptive expansion.
    Returns the matched signal name or None.
    """
    if out_of_candidate_error:
        return "out_of_candidate_tool_call"

    text = (assistant_text or "").strip()
    if text:
        for pat in INSUFFICIENCY_PATTERNS:
            if pat.search(text):
                return "explicit_insufficiency_text"

    if no_tool_calls and text and any(kw in text for kw in ("无法", "不能", "缺少", "unavailable", "cannot")):
        return "empty_call_inability"

    if tool_error_categories and "unknown_tool" in tool_error_categories:
        return "unknown_tool_hallucination"

    return None


class ToolRouter:
    """Permission-aware tool retriever supporting all, topk, and adaptive modes."""

    def __init__(
        self,
        registry: ToolRegistry,
        auth_manager: AuthManager,
        *,
        embed_fn: Callable[[list[str]], Awaitable[list[list[float]]]] | None = None,
        embedding_model: str | None = None,
        cache_dir: str | Path | None = None,
        initial_k: int = 5,
        expanded_k: int = 10,
    ):
        self.registry = registry
        self.auth_manager = auth_manager
        self.initial_k = max(1, int(initial_k))
        self.expanded_k = max(self.initial_k, int(expanded_k))
        self.cache_dir = cache_dir if cache_dir is not None else os.getenv("EMBEDDING_CACHE_DIR", "artifacts/cache")

        if embed_fn is not None:
            self._embed_fn = embed_fn
            self.embedding_model = embedding_model or "custom-embedder"
        else:
            provider = (os.getenv("EMBEDDING_PROVIDER") or "openai").strip().lower()
            if provider == "local_char":
                self._embed_fn = local_char_ngram_embed
                self.embedding_model = embedding_model or "local-char-ngram-v1"
            else:
                from agent.llm_client import OpenAICompatibleClient

                client = OpenAICompatibleClient()
                self._embed_fn = client.create_embeddings
                self.embedding_model = embedding_model or client.embedding_model

    def authorized_specs_for_role(self, role: str) -> list[ToolSpec]:
        return [
            spec
            for spec in self.registry.list_tools()
            if self.auth_manager.is_authorized(role, spec.unified_name)
        ]

    @staticmethod
    def build_retrieval_queries(
        user_message: str,
        current_subtask: str = "",
        recent_feedback: str = "",
    ) -> list[str]:
        parts = [user_message.strip()]
        if current_subtask.strip():
            parts.append(f"当前子任务: {current_subtask.strip()}")
        if recent_feedback.strip():
            parts.append(f"最近工具反馈: {recent_feedback.strip()[:240]}")
        full_query = "\n".join(parts)

        # Split multi-step requests into sub-clauses so each step tool recalls strongly
        raw_clauses = re.split(r"[，,。；;]|(?:然后|并且|并|再)(?=[\u4e00-\u9fffA-Za-z])", user_message)
        clauses = [c.strip() for c in raw_clauses if len(c.strip()) >= 3]
        queries = [full_query]
        if len(clauses) > 1:
            for clause in clauses[:5]:
                if clause not in queries:
                    queries.append(clause)
        return queries

    async def _embed_queries(self, queries: list[str]) -> list[list[float]]:
        if not hasattr(self, "_query_vec_cache"):
            self._query_vec_cache: dict[str, list[float]] = {}
        missing = [q for q in queries if q not in self._query_vec_cache]
        if missing:
            vecs = await self._embed_fn(missing)
            for q, v in zip(missing, vecs):
                self._query_vec_cache[q] = v
        return [self._query_vec_cache[q] for q in queries]

    async def route(
        self,
        *,
        role: str,
        mode: str,
        user_message: str,
        current_subtask: str = "",
        recent_feedback: str = "",
        expanded: bool = False,
    ) -> RoutingDecision:
        if mode not in ROUTING_MODES:
            raise ValueError(f"Unsupported routing mode '{mode}'. Expected one of {ROUTING_MODES}")

        start = time.monotonic()
        authorized = self.authorized_specs_for_role(role)

        if mode == "all":
            names = [spec.unified_name for spec in authorized]
            return RoutingDecision(
                mode=mode,
                role=role,
                candidate_tools=names,
                retrieval_latency_ms=(time.monotonic() - start) * 1000.0,
                embedding_model="none(all)",
                k_used=len(names),
                expanded=False,
                scores={name: 1.0 for name in names},
            )

        if not authorized:
            return RoutingDecision(
                mode=mode,
                role=role,
                candidate_tools=[],
                retrieval_latency_ms=(time.monotonic() - start) * 1000.0,
                embedding_model=self.embedding_model,
                k_used=0,
                expanded=expanded,
            )

        tool_vectors = await self.registry.ensure_embeddings(
            self._embed_fn,
            model_id=self.embedding_model,
            cache_dir=self.cache_dir,
        )
        queries = self.build_retrieval_queries(user_message, current_subtask, recent_feedback)
        query_vecs = await self._embed_queries(queries)

        scored: list[tuple[float, ToolSpec]] = []
        for spec in authorized:
            t_vec = tool_vectors.get(spec.unified_name, [])
            score = max(cosine_similarity(q_vec, t_vec) for q_vec in query_vecs)
            scored.append((score, spec))

        scored.sort(key=lambda item: (-item[0], item[1].unified_name))

        target_k = self.expanded_k if (mode == "adaptive" and expanded) else self.initial_k
        selected = scored[:target_k]
        candidate_names = [spec.unified_name for _, spec in selected]
        score_map = {spec.unified_name: round(score, 6) for score, spec in selected}

        return RoutingDecision(
            mode=mode,
            role=role,
            candidate_tools=candidate_names,
            retrieval_latency_ms=(time.monotonic() - start) * 1000.0,
            embedding_model=self.embedding_model,
            k_used=target_k,
            expanded=bool(mode == "adaptive" and expanded),
            scores=score_map,
        )
