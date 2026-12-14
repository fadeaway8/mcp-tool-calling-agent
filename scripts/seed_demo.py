"""
Seed script for the fixed demonstration dataset (Day 1 & Day 3).

Creates an isolated data directory (TOOL_DATA_ROOT, default ./demo_data),
writes metric specification documents and sample log files, and initializes
the read-only demo SQLite database with deterministic request metrics.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

DEFAULT_DATA_ROOT = Path(__file__).resolve().parent.parent / "demo_data"


METRICS_SPEC_CONTENT = """# 服务请求错误率指标说明

## 1. 数据来源
- SQLite 数据库表：`request_logs`
  - `log_date` (TEXT): 日期，格式 `YYYY-MM-DD`
  - `version` (TEXT): 服务版本，当前包含 `v1.0`、`v1.1`、`v2.0`
  - `total_requests` (INTEGER): 当日总请求数
  - `error_count` (INTEGER): 当日错误请求数
  - `region` (TEXT): 部署区域（`cn-east`、`cn-north`）
- 部署记录表：`deployments`
  - `version` (TEXT): 版本号
  - `released_at` (TEXT): 发布日期
  - `owner` (TEXT): 负责人
  - `notes` (TEXT): 变更说明

## 2. 指标口径定义
- **版本整体错误率 (Error Rate)**：
  `error_rate = SUM(error_count) / SUM(total_requests)`
  - 注意：必须先对同一版本的 `error_count` 和 `total_requests` 分别求和再相除，**禁止**对每日错误率直接取算术平均。
  - 百分比表示：`error_rate * 100%`，保留 2 位小数（例如 `0.015` 记为 `1.50%`）。
- **版本间错误率差异 (Delta)**：
  `delta = error_rate(target_version) - error_rate(baseline_version)`
  - 例如：`v1.1` 相比 `v1.0` 的差异为 `1.50% - 1.00% = +0.50%`（即上升 0.50 个百分点）；`v2.0` 相比 `v1.1` 的差异为 `0.50% - 1.50% = -1.00%`（即下降 1.00 个百分点）。
- **可用率 (Availability)**：
  `availability = 1 - error_rate`

## 3. 输出要求
- 回答涉及数值指标时，需附上查询到的原始分子（总错误数）、分母（总请求数）与计算公式或计算工具结果。
"""

INCIDENT_LOG_CONTENT = """2026-12-03T10:12:04Z INFO version=v1.1 region=cn-east deployed release=20261203.1
2026-12-03T14:22:19Z WARN version=v1.1 region=cn-east timeout_rate_spike upstream=auth-svc errors=45
2026-12-04T09:05:11Z WARN version=v1.1 region=cn-north retry_exhausted errors=30
2026-12-05T08:00:00Z INFO version=v2.0 region=cn-east hotfix_timeout_pool_applied
"""


def seed_demo(data_root: str | Path | None = None, db_path: str | Path | None = None) -> dict:
    root = Path(data_root or os.getenv("TOOL_DATA_ROOT") or DEFAULT_DATA_ROOT).resolve()
    root.mkdir(parents=True, exist_ok=True)

    spec_path = root / "metrics_spec.md"
    spec_path.write_text(METRICS_SPEC_CONTENT, encoding="utf-8")

    log_path = root / "service_errors.log"
    log_path.write_text(INCIDENT_LOG_CONTENT, encoding="utf-8")

    target_db = Path(db_path or os.getenv("SQL_DB_PATH") or (root / "metrics.db")).resolve()
    target_db.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target_db))
    try:
        conn.execute("DROP TABLE IF EXISTS request_logs")
        conn.execute("DROP TABLE IF EXISTS deployments")

        conn.execute(
            """
            CREATE TABLE request_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_date TEXT NOT NULL,
                version TEXT NOT NULL,
                total_requests INTEGER NOT NULL,
                error_count INTEGER NOT NULL,
                region TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE deployments (
                version TEXT PRIMARY KEY,
                released_at TEXT NOT NULL,
                owner TEXT NOT NULL,
                notes TEXT NOT NULL
            )
            """
        )

        request_rows = [
            ("2026-12-01", "v1.0", 10000, 120, "cn-east"),
            ("2026-12-02", "v1.0", 10000, 80, "cn-north"),
            ("2026-12-03", "v1.1", 15000, 225, "cn-east"),
            ("2026-12-04", "v1.1", 10000, 150, "cn-north"),
            ("2026-12-05", "v2.0", 20000, 100, "cn-east"),
            ("2026-12-06", "v2.0", 30000, 150, "cn-north"),
        ]
        conn.executemany(
            """
            INSERT INTO request_logs (log_date, version, total_requests, error_count, region)
            VALUES (?, ?, ?, ?, ?)
            """,
            request_rows,
        )

        deployment_rows = [
            ("v1.0", "2026-11-28", "alice", "Initial production release"),
            ("v1.1", "2026-12-03", "bob", "Added synchronous auth middleware"),
            ("v2.0", "2026-12-05", "carol", "Switched auth client to async pooled mode"),
        ]
        conn.executemany(
            """
            INSERT INTO deployments (version, released_at, owner, notes)
            VALUES (?, ?, ?, ?)
            """,
            deployment_rows,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "data_root": str(root),
        "spec_file": str(spec_path),
        "log_file": str(log_path),
        "db_path": str(target_db),
        "versions": ["v1.0", "v1.1", "v2.0"],
    }


if __name__ == "__main__":
    summary = seed_demo()
    print(f"Demo data seeded: {summary}")
