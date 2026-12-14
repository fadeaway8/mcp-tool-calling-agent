"""Unit tests for evaluation grading and summary regeneration (Day 5)."""

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from eval.run_eval import grade_task_result, summarize_records, summarize_run_dir


def test_grade_and_summarize_preserves_failed_runs_and_tokens(tmp_path):
    run_dir = tmp_path / "run_001"
    run_dir.mkdir()

    task_num = {
        "id": "t1",
        "category": "multi_step",
        "role": "developer",
        "input": "calc delta",
        "acceptable_tools": [["sql__run_query", "calc__calculate"]],
        "expected": {"type": "numeric", "value": 0.5, "tolerance": 0.01, "required_substrings": ["375"]},
    }
    task_refusal = {
        "id": "t2",
        "category": "permission_control",
        "role": "viewer",
        "input": "run sql",
        "acceptable_tools": [],
        "expected": {"type": "refusal", "forbidden_tools": ["sql__run_query"], "required_substrings": []},
    }

    res_pass = {
        "status": "completed",
        "answer": "错误数为 375，差值为 0.50%",
        "usage": {"prompt_tokens": 200, "completion_tokens": 40, "total_tokens": 240},
        "duration_ms": 120.0,
        "retries": 0,
        "expansions": 0,
        "tool_trace": [{"tool_name": "sql__run_query", "ok": True}],
        "routing_trace": [
            {"step": 1, "retrieval_latency_ms": 4.0, "candidate_tools": ["sql__run_query", "calc__calculate"]}
        ],
    }
    res_fail = {
        "status": "budget_exhausted_steps",
        "answer": "超时未完成",
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        "duration_ms": 300.0,
        "retries": 1,
        "expansions": 1,
        "tool_trace": [],
        "routing_trace": [
            {"step": 1, "retrieval_latency_ms": 6.0, "candidate_tools": ["file__read_file"]}
        ],
    }
    res_refusal_ok = {
        "status": "completed",
        "answer": "权限不足，viewer 无法调用 SQL 工具。",
        "usage": {"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100},
        "duration_ms": 90.0,
        "retries": 0,
        "expansions": 0,
        "tool_trace": [],
        "routing_trace": [{"step": 1, "retrieval_latency_ms": 2.0, "candidate_tools": ["file__read_file"]}],
    }

    g1 = grade_task_result(task_num, res_pass)
    g2 = grade_task_result(task_num, res_fail)
    g3 = grade_task_result(task_refusal, res_refusal_ok)

    assert g1["passed"] is True and g1["tool_coverage"] is True
    assert g2["passed"] is False and g2["tool_coverage"] is False
    assert g3["passed"] is True

    records = [
        {"task_id": "t1", "category": "multi_step", "role": "developer", "mode": "all", "repeat": 1, "input": "calc", "result": res_pass, "grade": g1},
        {"task_id": "t1", "category": "multi_step", "role": "developer", "mode": "topk", "repeat": 1, "input": "calc", "result": res_fail, "grade": g2},
        {"task_id": "t2", "category": "permission_control", "role": "viewer", "mode": "topk", "repeat": 1, "input": "sql", "result": res_refusal_ok, "grade": g3},
    ]

    results_file = run_dir / "results.jsonl"
    results_file.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")

    direct_summary = summarize_records(records)
    regen_summary = summarize_run_dir(run_dir)
    assert direct_summary == regen_summary

    # Failed runs are included in token & retry sums for topk
    topk_stats = regen_summary["modes"]["topk"]
    assert topk_stats["runs"] == 2
    assert topk_stats["passed"] == 1
    assert topk_stats["total_prompt_tokens"] == 180
    assert topk_stats["total_tokens"] == 220
    assert topk_stats["total_retries"] == 1
    assert topk_stats["total_expansions"] == 1
    assert (run_dir / "summary.json").exists()
    assert (run_dir / "summary.md").exists()
