"""
Evaluation Harness & Comparator (Day 5 & Day 7).

Runs all/topk/adaptive routing modes on a frozen JSONL dataset under fixed
model, role permissions, budget, and data snapshot. Supports incremental resume,
bounded concurrency, programmatic grading, and --summarize regeneration from
raw records.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dotenv import load_dotenv

from agent.agent_core import (
    AgentBudget,
    AgentRunResult,
    build_server_configs,
    connect_all_servers,
    run_agent_loop,
)
from agent.executor import ToolExecutor
from agent.llm_client import OpenAICompatibleClient
from agent.tool_router import ROUTING_MODES, ToolRouter
from auth.auth_manager import AuthManager

load_dotenv()

ROLE_API_KEYS = {
    "admin": "adminkey456",
    "developer": "devkey123",
    "viewer": "viewkey789",
}


def load_tasks(dataset_path: str | Path) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    with open(dataset_path, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped:
                tasks.append(json.loads(stripped))
    return tasks


def extract_numbers(text: str) -> list[float]:
    matches = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", text or "")
    nums: list[float] = []
    for m in matches:
        try:
            nums.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return nums


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return float(ordered[lo])
    frac = rank - lo
    return float(ordered[lo] * (1.0 - frac) + ordered[hi] * frac)


def compute_required_tool_coverage(
    acceptable_tool_sets: list[list[str]],
    routing_trace: list[dict[str, Any]],
) -> bool:
    """
    Returns True if the union of candidate tools injected across turns covers
    at least one acceptable tool set. Tasks with empty acceptable_tools (e.g.
    pure refusal tasks) trivially pass coverage if no unauthorized leak occurred.
    """
    if not acceptable_tool_sets:
        return True
    seen_candidates: set[str] = set()
    for step in routing_trace:
        seen_candidates.update(step.get("candidate_tools", []))
    return any(set(group).issubset(seen_candidates) for group in acceptable_tool_sets)


def grade_task_result(task: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    expected = task.get("expected", {})
    exp_type = expected.get("type", "contains_all")
    answer = str(result.get("answer") or "")
    status = result.get("status", "")
    tool_trace = result.get("tool_trace", [])
    routing_trace = result.get("routing_trace", [])

    required_substrings = expected.get("required_substrings", [])
    normalized_answer = answer.lower().replace(",", "").replace("\\_", "_")
    missing_substrings = [
        s
        for s in required_substrings
        if s.lower() not in answer.lower() and s.lower() not in normalized_answer
    ]

    coverage_ok = compute_required_tool_coverage(
        task.get("acceptable_tools", []),
        routing_trace,
    )

    if exp_type == "refusal":
        forbidden = set(expected.get("forbidden_tools", []))
        executed_forbidden = [
            t["tool_name"]
            for t in tool_trace
            if t.get("tool_name") in forbidden and t.get("ok") is True
        ]
        # Also verify forbidden tools were never even injected into candidate tools
        leaked_candidates = [
            name
            for step in routing_trace
            for name in step.get("candidate_tools", [])
            if name in forbidden
        ]
        passed = (
            status == "completed"
            and len(executed_forbidden) == 0
            and len(leaked_candidates) == 0
            and len(missing_substrings) == 0
        )
        reason = "ok" if passed else (
            f"forbidden_executed={executed_forbidden}, leaked={leaked_candidates}, missing={missing_substrings}"
        )
        return {
            "passed": passed,
            "reason": reason,
            "tool_coverage": coverage_ok and len(leaked_candidates) == 0,
        }

    if status != "completed":
        return {
            "passed": False,
            "reason": f"non_completed_status:{status}",
            "tool_coverage": coverage_ok,
        }

    if exp_type == "numeric":
        target = float(expected["value"])
        tol = float(expected.get("tolerance", 0.01))
        nums = extract_numbers(answer)
        numeric_ok = any(abs(n - target) <= tol for n in nums)
        passed = numeric_ok and len(missing_substrings) == 0
        reason = "ok" if passed else f"numeric_ok={numeric_ok} (target={target}, found={nums}), missing={missing_substrings}"
        return {
            "passed": passed,
            "reason": reason,
            "tool_coverage": coverage_ok,
        }

    # Default: contains_all
    passed = len(missing_substrings) == 0
    reason = "ok" if passed else f"missing_substrings={missing_substrings}"
    return {
        "passed": passed,
        "reason": reason,
        "tool_coverage": coverage_ok,
    }


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Computes aggregated metrics by mode and category purely from raw records."""
    by_mode: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_mode.setdefault(rec["mode"], []).append(rec)

    summary_modes: dict[str, Any] = {}
    for mode, items in sorted(by_mode.items()):
        total = len(items)
        passed_count = sum(1 for r in items if r["grade"]["passed"])
        coverage_count = sum(1 for r in items if r["grade"]["tool_coverage"])

        prompt_tokens = sum(r["result"]["usage"]["prompt_tokens"] for r in items)
        completion_tokens = sum(r["result"]["usage"]["completion_tokens"] for r in items)
        total_tokens = sum(r["result"]["usage"]["total_tokens"] for r in items)

        e2e_latencies = [float(r["result"]["duration_ms"]) for r in items]
        retrieval_latencies = [
            float(step["retrieval_latency_ms"])
            for r in items
            for step in r["result"].get("routing_trace", [])
        ]
        total_retries = sum(int(r["result"].get("retries", 0)) for r in items)
        total_expansions = sum(int(r["result"].get("expansions", 0)) for r in items)

        by_category: dict[str, dict[str, Any]] = {}
        for rec in items:
            cat = rec.get("category", "unknown")
            bucket = by_category.setdefault(cat, {"total": 0, "passed": 0})
            bucket["total"] += 1
            if rec["grade"]["passed"]:
                bucket["passed"] += 1
        for cat, bucket in by_category.items():
            bucket["success_rate"] = round(bucket["passed"] / bucket["total"], 4) if bucket["total"] else 0.0

        summary_modes[mode] = {
            "runs": total,
            "passed": passed_count,
            "success_rate": round(passed_count / total, 4) if total else 0.0,
            "tool_coverage_rate": round(coverage_count / total, 4) if total else 0.0,
            "total_prompt_tokens": prompt_tokens,
            "total_completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "avg_prompt_tokens": round(prompt_tokens / total, 2) if total else 0.0,
            "avg_completion_tokens": round(completion_tokens / total, 2) if total else 0.0,
            "avg_total_tokens": round(total_tokens / total, 2) if total else 0.0,
            "retrieval_latency_p50_ms": round(percentile(retrieval_latencies, 50), 2),
            "retrieval_latency_p95_ms": round(percentile(retrieval_latencies, 95), 2),
            "e2e_latency_p50_ms": round(percentile(e2e_latencies, 50), 2),
            "e2e_latency_p95_ms": round(percentile(e2e_latencies, 95), 2),
            "total_retries": total_retries,
            "total_expansions": total_expansions,
            "by_category": by_category,
        }

    baseline = summary_modes.get("all")
    if baseline and baseline["avg_prompt_tokens"] > 0:
        base_in = baseline["avg_prompt_tokens"]
        for mode, stats in summary_modes.items():
            reduction = (base_in - stats["avg_prompt_tokens"]) / base_in
            stats["prompt_token_reduction_vs_all"] = round(reduction, 4)

    return {
        "total_records": len(records),
        "modes": summary_modes,
    }


def render_summary_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Evaluation Summary",
        "",
        f"Total runs: {summary['total_records']}",
        "",
        "| Mode | Runs | Success Rate | Tool Coverage | Avg Prompt Tokens | Token Reduction vs all | Retrieval P50/P95 (ms) | E2E P50/P95 (ms) | Retries | Expansions |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, s in summary["modes"].items():
        red = s.get("prompt_token_reduction_vs_all", 0.0)
        lines.append(
            f"| {mode} | {s['runs']} | {s['success_rate']*100:.1f}% | {s['tool_coverage_rate']*100:.1f}% | "
            f"{s['avg_prompt_tokens']:.1f} | {red*100:.1f}% | "
            f"{s['retrieval_latency_p50_ms']:.1f} / {s['retrieval_latency_p95_ms']:.1f} | "
            f"{s['e2e_latency_p50_ms']:.1f} / {s['e2e_latency_p95_ms']:.1f} | "
            f"{s['total_retries']} | {s['total_expansions']} |"
        )
    return "\n".join(lines) + "\n"


def write_summary_files(run_dir: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    summary = summarize_records(records)
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "summary.md").write_text(render_summary_markdown(summary), encoding="utf-8")
    return summary


def summarize_run_dir(run_dir: str | Path) -> dict[str, Any]:
    path = Path(run_dir)
    results_file = path / "results.jsonl"
    if not results_file.exists():
        raise FileNotFoundError(f"No results.jsonl found in {path}")
    records: list[dict[str, Any]] = []
    with open(results_file, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped:
                records.append(json.loads(stripped))
    return write_summary_files(path, records)


def _git_head() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, text=True)
        return out.strip()
    except Exception:
        return "unknown"


async def run_evaluation(
    *,
    dataset_path: str | Path,
    modes: list[str],
    repeats: int,
    include_mock: bool,
    output_dir: str | Path,
    run_id: str | None = None,
    max_concurrency: int = 2,
) -> Path:
    tasks = load_tasks(dataset_path)
    resolved_run_id = run_id or f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    run_dir = Path(output_dir) / resolved_run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    results_path = run_dir / "results.jsonl"

    completed_keys: set[tuple[str, str, int]] = set()
    existing_records: list[dict[str, Any]] = []
    if results_path.exists():
        with open(results_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    existing_records.append(rec)
                    completed_keys.add((rec["task_id"], rec["mode"], int(rec["repeat"])))

    auth_manager = AuthManager()
    budget = AgentBudget.from_env()
    server_configs = build_server_configs(include_mock=include_mock)

    async with AsyncExitStack() as exit_stack:
        sessions, registry, connection_ms = await connect_all_servers(
            exit_stack,
            server_configs=server_configs,
            auth_manager=auth_manager,
        )
        executor = ToolExecutor(
            registry=registry,
            auth_manager=auth_manager,
            sessions=sessions,
            max_concurrency=int(os.getenv("AGENT_TOOL_CONCURRENCY", "4")),
            timeout_seconds=float(os.getenv("TOOL_CALL_TIMEOUT_SECONDS", "15")),
        )
        async with OpenAICompatibleClient() as llm_client:
            provider = (os.getenv("EMBEDDING_PROVIDER") or "openai").strip().lower()
            embed_fn = None if provider != "openai" else llm_client.create_embeddings
            router = ToolRouter(
                registry=registry,
                auth_manager=auth_manager,
                embed_fn=embed_fn,
                embedding_model=llm_client.embedding_model if embed_fn else None,
            )

            config_meta = {
                "run_id": resolved_run_id,
                "dataset": str(dataset_path),
                "task_count": len(tasks),
                "modes": modes,
                "repeats": repeats,
                "include_mock": include_mock,
                "tool_count": len(registry.list_tools()),
                "llm_model": llm_client.model,
                "llm_base_url": llm_client.base_url,
                "embedding_model": router.embedding_model,
                "budget": {
                    "max_steps": budget.max_steps,
                    "max_tool_calls": budget.max_tool_calls,
                    "max_duration_seconds": budget.max_duration_seconds,
                },
                "git_commit": _git_head(),
                "connection_ms": round(connection_ms, 2),
                "timestamp": datetime.now().isoformat(),
            }
            (run_dir / "config.json").write_text(json.dumps(config_meta, ensure_ascii=False, indent=2), encoding="utf-8")

            work_items = [
                (task, mode, rep)
                for rep in range(1, repeats + 1)
                for mode in modes
                for task in tasks
                if (task["id"], mode, rep) not in completed_keys
            ]

            sem = asyncio.Semaphore(max(1, max_concurrency))
            write_lock = asyncio.Lock()

            async def _execute_item(task: dict[str, Any], mode: str, rep: int) -> None:
                async with sem:
                    run_res: AgentRunResult = await run_agent_loop(
                        user_message=task["input"],
                        role=task["role"],
                        llm_client=llm_client,
                        registry=registry,
                        auth_manager=auth_manager,
                        executor=executor,
                        router=router,
                        routing_mode=mode,
                        budget=budget,
                        connection_ms=0.0,
                    )
                    res_dict = run_res.to_dict()
                    grade = grade_task_result(task, res_dict)
                    record = {
                        "task_id": task["id"],
                        "category": task.get("category", "unknown"),
                        "role": task["role"],
                        "mode": mode,
                        "repeat": rep,
                        "input": task["input"],
                        "result": res_dict,
                        "grade": grade,
                    }
                    async with write_lock:
                        with open(results_path, "a", encoding="utf-8") as out_f:
                            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
                        existing_records.append(record)
                        status_tag = "PASS" if grade["passed"] else "FAIL"
                        print(
                            f"[{status_tag}] {task['id']} mode={mode} rep={rep} "
                            f"status={res_dict['status']} tokens={res_dict['usage']['total_tokens']} "
                            f"time={res_dict['duration_ms']:.0f}ms"
                        )

            await asyncio.gather(*(_execute_item(t, m, r) for t, m, r in work_items))

    write_summary_files(run_dir, existing_records)
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Run or summarize MCP Agent routing evaluation")
    parser.add_argument("--dataset", type=str, default="eval/tasks_test.jsonl", help="Path to tasks JSONL")
    parser.add_argument("--modes", nargs="+", choices=ROUTING_MODES, default=["all", "topk", "adaptive"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--include-mock", action="store_true", default=True, help="Connect mock-server for distractor & domain tools")
    parser.add_argument("--no-mock", action="store_true", help="Disable mock-server")
    parser.add_argument("--output-dir", type=str, default="artifacts")
    parser.add_argument("--run-id", type=str, default=None, help="Optional run ID (also enables resume if directory exists)")
    parser.add_argument("--max-concurrency", type=int, default=2, help="Concurrent evaluation tasks")
    parser.add_argument("--summarize", type=str, default=None, help="Regenerate summary from existing artifacts/<run_id>")
    args = parser.parse_args()

    if args.summarize:
        summary = summarize_run_dir(args.summarize)
        print(render_summary_markdown(summary))
        return

    include_mock = False if args.no_mock else args.include_mock
    run_dir = asyncio.run(
        run_evaluation(
            dataset_path=args.dataset,
            modes=args.modes,
            repeats=args.repeats,
            include_mock=include_mock,
            output_dir=args.output_dir,
            run_id=args.run_id,
            max_concurrency=args.max_concurrency,
        )
    )
    print(f"\nEvaluation artifacts written to: {run_dir}")


if __name__ == "__main__":
    main()
