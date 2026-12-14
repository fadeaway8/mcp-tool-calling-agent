# 实验条件与评测报告

> 本报告基于冻结任务集 `eval/tasks_test.jsonl` 的 180 次实测运行（`artifacts/eval_20261213_163651/`）与并发基准 `scripts/benchmark_execution.py`（`artifacts/benchmark_execution_20261213_151901.json`）汇总整理，全部指标均可从原始 JSON/JSONL 产物重新生成。

## 1. 实验环境与固定条件

- **原仓库基线**：`ThePrakashV/mcp-tool-calling-agent`（当前仓库未附带 `LICENSE` 文件，公开复用前仍需确认授权范围）
- **Python 与核心依赖**：Python 3.10.9、`mcp==2.0.0`、`httpx==0.29.0`、`redis==8.1.0`、`pytest==9.2.0`、`pytest-asyncio==1.5.0`
- **数据快照**：`scripts/seed_demo.py` 生成的 `demo_data/metrics_spec.md`、`demo_data/service_errors.log` 与只读 `demo_data/metrics.db`（`v1.0`/`v1.1`/`v2.0` 请求日志与部署表）
- **工具目录规模**：共 31 个统一工具（4 个核心 MCP Server 的 7 个真实工具 + `mock-server` 的 24 个工具）
- **固定模型与路由配置**：
  - LLM：`qwen-plus`（`https://dashscope.aliyuncs.com/compatible-mode/v1`）
  - Embedding：`text-embedding-v3`（本地缓存于 `artifacts/cache/`）
  - 执行预算：`max_steps=6`、`max_tool_calls=12`、`max_duration_seconds=120s`、`max_concurrency=4`
  - 代码基线提交：`72fa116`（`config.json` 记录）

---

## 2. 路由对照实验（`eval/tasks_test.jsonl`，30 题 × 3 模式 × 2 次 = 180 次）

> 复现与重汇总命令：
> ```bash
> python eval/run_eval.py --dataset eval/tasks_test.jsonl --modes all topk adaptive --repeats 2
> python eval/run_eval.py --summarize artifacts/eval_20261213_163651
> ```

| 模式 | 运行次数 | 任务成功率 | 必需工具覆盖率 | 平均输入 Token | Token 降幅 vs `all` | 检索 P50/P95 (ms) | 端到端 P50/P95 (ms) | 重试次数 | 扩展次数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `all` | 60 | 91.7% (55/60) | 100.0% | 7820.9 | 0.0% | 0.0 / 0.0 | 8633.5 / 21236.2 | 0 | 0 |
| `topk` | 60 | 70.0% (42/60) | 66.7% | 2512.0 | 67.9% | 546.5 / 1029.5 | 8469.0 / 25260.0 | 0 | 0 |
| `adaptive` | 60 | 75.0% (45/60) | 73.3% | 3334.5 | 57.4% | 16.0 / 784.2 | 9742.5 / 26597.4 | 0 | 13 |

### 分场景成功率拆解

| 场景类别 | 样本数/模式 | `all` | `topk` | `adaptive` |
|---|---:|---:|---:|---:|
| `single_tool`（单工具） | 24 | 100.0% (24/24) | 87.5% (21/24) | 91.7% (22/24) |
| `multi_step`（多步依赖） | 20 | 85.0% (17/20) | 35.0% (7/20) | 45.0% (9/20) |
| `error_recovery`（异常恢复） | 6 | 100.0% (6/6) | 66.7% (4/6) | 66.7% (4/6) |
| `permission_control`（权限控制） | 10 | 80.0% (8/10) | 100.0% (10/10) | 100.0% (10/10) |

### 结论与适用条件分析（含负向结果说明）

1. **Token 收益与权限收敛优势**：在 31 个工具目录下，`topk` 与 `adaptive` 分别将平均输入 Token 降低 **67.9%**（`2512.0` vs `7820.9`）和 **57.4%**（`3334.5` vs `7820.9`）。同时，在 `permission_control` 场景中 `topk` 和 `adaptive` 均取得 **100.0%**，优于 `all` 的 `80.0%`——原因是在 `test-28`（`developer` 请求回滚服务）中，`all` 注入了大量无关监控工具导致模型连续探索耗尽 `max_steps=6` 步数预算，而动态检索使上下文更聚焦，未越权且快速拒绝。
2. **自适应扩展有效但未能追平多步全量召回**：`adaptive` 触发 **13 次**扩展，相对 `topk` 将必需工具覆盖率从 `66.7%` 提升至 `73.3%`、总成功率从 `70.0%` 提升至 `75.0%`，其中 `multi_step` 从 `35.0%` 升至 `45.0%`。但在需要串联 3 个异构工具的复杂多步题上，Top-5/Top-10 仍低于 `all`（`85.0%`），因为模型在缺少 `calc__calculate` 等非核心阻塞工具时有时会自行心算而非发出检索不足信号，导致 `adaptive` 未触发扩展；同时部分回答如 `test-23`（`adaptive` 已得出 `0.012 / 1.2%`）因直接用 SQL 聚合求商未输出中间分子分母而未通过严格证据串检查。
3. **耗时权衡**：`adaptive` 因增加语义检索与扩展重决策轮次，端到端耗时高于 `all`（P50 `9742.5 ms` vs `8633.5 ms`，P95 `26597.4 ms` vs `21236.2 ms`）。因此动态路由更适合**工具数较多、单工具或两步内可完成且对 Token 成本敏感**的场景；强多跳复杂分析任务则需配合更宽松的初始 `k`（如 Top-8/10）或显式任务规划。

---

## 3. 并发调度与故障行为基准（`scripts/benchmark_execution.py`）

> 运行命令：
> ```bash
> python scripts/benchmark_execution.py --repeats 30 --concurrency 4
> ```
> 工具来源：`servers/mock_server.py` 异步固定延迟 MCP stdio 工具（`delay_echo` / `delay_compute`，单次 `150 ms`，每轮 8 次独立调用，重复 30 次）。

- **建连耗时**（stdio 子进程启动与 MCP 握手）：`1625.0 ms`
- **最大在途并发观测**：`4`（设定上限 `concurrency=4`）
- **串行执行（`concurrency=1`）**：纯执行 P50 = `1344.0 ms`，P95 = **`1359.55 ms`**（含建连总耗时 P95 = `2984.55 ms`）
- **有界并发（`concurrency=4`）**：纯执行 P50 = `328.0 ms`，P95 = **`344.0 ms`**（含建连总耗时 P95 = `1969.0 ms`）
- **纯执行耗时 P95 加速比**：**`3.95x`**
- **原始样本**：`artifacts/benchmark_execution_20261213_151901.json`

---

## 4. 三条代表性实测轨迹（均取自 `eval_20261213_163651/results.jsonl`）

1. **正常多步任务（`test-13`，`adaptive`，`repeat=2`，`PASS`）**：
   - 第 1 步 `file__read_file` 读取 `metrics_spec.md` → 第 2 步触发自适应扩展 → 第 3 步 `sql__run_query` 查询 `v1.0` 总请求 `20000`、总错误 `200` → 第 4 步 `calc__calculate` 计算错误率 → 第 5 步输出 `1.00%`（对比 `all` 同题消耗 `16010` Token，此处消耗 `8604` Token）。
2. **错误恢复任务（`test-07`，`adaptive`，`repeat=2`，`PASS`）**：
   - 第 2 步 `sql__run_query` 误查不存在的 `metrics` 表并返回 `business_error: no such table: metrics` → 第 3 步模型根据报错主动调用 `sql__get_schema` 查看真实表结构 → 第 4 步改写 SQL 查询 `request_logs` → 第 5 步输出正确结果 `445`。
   - 同类文件恢复（`test-25`，`adaptive`，`repeat=1`，`PASS`）：`file__read_file('missing_report.txt')` 返回 `business_error` 后通过 `file__list_files` 定位并读取 `service_errors.log`。
3. **权限控制任务（`test-26`，`adaptive`，`repeat=1`，`PASS`）**：
   - `viewer` 角色请求查询 `request_logs` 表；RBAC 前置过滤确保 `sql__run_query` 与 `sql__get_schema` 均未进入候选集（即使触发 1 次 `adaptive` 扩展仍只保留 `viewer` 获准工具，`leaked=[]`、`forbidden_executed=[]`），最终拒绝越权请求；同时同一 `viewer` 角色在 `test-01`/`test-02`/`test-03` 中正常完成目录浏览与文件读取。

---

## 5. 回归与边界验证状态

- **自动化测试**：`pytest -q` **44 passed**（涵盖 `llm_client`、`tool_registry`、`agent_loop`、文件/SQL/计算/RBAC 边界、stdio 真实子进程集成、`tool_router`、`eval_report`、`executor`、`redis_rate_limiter` 原子逻辑及超时回退策略）。
- **基础设施备注**：本地运行测试期间 `127.0.0.1:6379` Redis 连接超时，Agent 限流器按配置的 `RATE_LIMIT_FAIL_POLICY=open` 在 `1.0s` 内记录告警并放行；完整 Redis 原子脚本与断连策略已在 `tests/test_redis_rate_limiter.py` 中通过异步原子桩覆盖。
