# MCP Tool-Calling Agent（多工具路由与可控多轮执行改造版）

基于开源骨架 [`ThePrakashV/mcp-tool-calling-agent`](https://github.com/ThePrakashV/mcp-tool-calling-agent) 改造，补齐 **OpenAI 兼容模型适配、有预算的多轮执行、文件/SQL/计算安全边界、权限感知动态工具检索、有界并发与异步原子限流、以及冻结任务集对照评测**。

> **开源许可说明**：原仓库未附带 `LICENSE` 文件；如需公开发布或商业复用原项目代码，请先向原仓库作者确认授权范围。

---

## 一、原项目已有能力 vs 本次改造新增

| 模块 | 原项目已有能力 | 本次改造新增与加固 |
|---|---|---|
| 模型接入 | 硬编码本地 Ollama `/api/chat` 单轮调用 | 新增 [agent/llm_client.py](agent/llm_client.py)：`httpx` 异步 OpenAI 兼容接口（Chat + `/embeddings`）、`tool_calls` 容错解析与 Token `usage` 统计 |
| 多轮执行与注册 | 单轮 `call_ollama -> gather -> call_ollama`，工具名扁平映射 | 新增 [agent/tool_registry.py](agent/tool_registry.py)：`<server>__<tool>` 统一命名、跨 Server 重名消歧、JSON Schema 校验、向量磁盘缓存；重构 [agent/agent_core.py](agent/agent_core.py) 支持步数/调用次数/总时长预算的多轮循环与 CLI |
| 工具安全边界 | `file_server` 允许整个项目根目录（含 `.env`）；`sql_server` 仅关键词拦截；`python_server` 子进程 `exec()` | 加固 [servers/file_server.py](servers/file_server.py)（`TOOL_DATA_ROOT` + `realpath` + `commonpath` + 后缀/大小限制）、[servers/sql_server.py](servers/sql_server.py)（建库迁至 `seed_demo.py`、只读 URI + `set_authorizer` + `progress_handler` 超时 + 行数上限 + `get_schema`）、[servers/python_server.py](servers/python_server.py)（AST 白名单受控 `calculate`） |
| 权限感知动态路由 | 无路由，全量注入工具 | 新增 [agent/tool_router.py](agent/tool_router.py)、[servers/mock_server.py](servers/mock_server.py)（异步工具）与 [tests/fixtures/tool_catalog.json](tests/fixtures/tool_catalog.json)：支持 `all` / `topk` / `adaptive` 三种模式及 RBAC 前置过滤 |
| 执行器、重试与限流 | 无界 `gather`；所有工具统一 `@with_retry`；同步非原子 `RedisRateLimiter` | 新增 [agent/executor.py](agent/executor.py)（`Semaphore` 有界并发、前置鉴权+候选集+Schema 三重校验、错误分类）；改造 [tools/retry_utils.py](tools/retry_utils.py)（只读白名单重试，写操作超时不自动重试）；改造 [auth/redis_rate_limiter.py](auth/redis_rate_limiter.py)（`redis.asyncio` + Lua 原子滑动窗口 + 故障策略） |
| 可观测性与评测 | 基础 JSON 日志与成功/异常计数 | 扩展 [observability/metrics.py](observability/metrics.py) 区分 `success` / `business_error` / `mcp_error` / 超时 / 限流；新增 [eval/tasks_dev.jsonl](eval/tasks_dev.jsonl)、[eval/tasks_test.jsonl](eval/tasks_test.jsonl)、[eval/run_eval.py](eval/run_eval.py) 与 [scripts/benchmark_execution.py](scripts/benchmark_execution.py) |

---

## 二、快速启动

### 1. 获取代码并安装依赖

已验证运行环境：Python 3.10.9。以下命令在仓库根目录执行。

```powershell
git clone https://github.com/fadeaway8/mcp-tool-calling-agent.git
cd mcp-tool-calling-agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 配置环境变量与演示数据

```powershell
copy .env.example .env
# 在 .env 中填写 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL（以及可选 EMBEDDING_*）

python scripts/seed_demo.py
```

`.env.example` 中的 Agent API Key 仅用于本地演示；实际部署时请自行生成并替换。真实 `.env`、虚拟环境、演示数据库和评测运行产物均不纳入版本控制。

### 3. 启动 Redis（如本机尚未启动 6379）

```powershell
docker compose up -d redis
```

---

## 三、常用验收入口

```powershell
# 1. 查看已发现的统一工具清单（加 --include-mock 可含测试工具目录）
python -m agent.agent_core --list-tools

# 2. 单次 CLI 任务执行（支持 all / topk / adaptive）
python -m agent.agent_core --routing adaptive --message "读取演示目录中的指标说明，查询数据库并计算 v1.1 与 v1.0 的错误率差异"

# 3. 运行全量单元测试与边界集成测试
pytest -q

# 4. 运行串并行并发调度基准（异步固定延迟 MCP 工具）
python scripts/benchmark_execution.py --repeats 30 --concurrency 4

# 5. 运行冻结任务集三模式对照实验与重新汇总
python eval/run_eval.py --dataset eval/tasks_test.jsonl --modes all topk adaptive --repeats 2
python eval/run_eval.py --summarize artifacts/<run_id>
```

实验条件、对比指标与原始产物索引见 [docs/RESULTS.md](docs/RESULTS.md)。


## 四、代码与文档导航

```text
agent/                 多轮 Agent、模型客户端、工具注册、动态路由与执行器
auth/                  API Key、角色权限与 Redis 限流
client/                MCP stdio 客户端
servers/               文件、GitHub、只读 SQL、受控计算与 Mock Server
tools/                 重试与超时工具
observability/         日志与 Prometheus 指标
scripts/               演示数据初始化与并发基准
eval/                  冻结任务集、评测与报告汇总
tests/                 单元测试和 MCP 子进程集成测试
docs/RESULTS.md        已有实验结果及复现命令
docs/phases/           原项目 13 个阶段的历史学习笔记
k8s/                   原项目 Kubernetes 部署示例
```

执行流程：用户请求 → 身份与角色校验 → MCP 工具发现与注册 → 权限过滤与路由 → 模型决策 → 有界并发执行工具 → 结果回填；到达答案或执行预算后停止。

### 阶段笔记索引

阶段笔记保留原始内容与语言，记录旧版实现。当前启动方式、接口及安全边界以本 README、源码和测试为准；Docker/Kubernetes 示例需要结合当前 CLI 参数与部署环境调整。

| 阶段 | 主题 |
|---|---|
| 1 | [Setup MCP Basics](docs/phases/Phase1_Setup_MCP_Basics.md) |
| 2 | [First MCP Server](docs/phases/Phase2_First_MCP_Server.md) |
| 3 | [MCP Client Tool Discovery](docs/phases/Phase3_MCP_Client_Tool_Discovery.md) |
| 4 | [LLM Tool Calling Agent Core](docs/phases/Phase4_LLM_Tool_Calling_Agent_Core.md) |
| 5 | [More Tools Multi Server](docs/phases/Phase5_More_Tools_Multi_Server.md) |
| 6 | [Async Parallel Retry Timeout](docs/phases/Phase6_Async_Parallel_Retry_Timeout.md) |
| 7 | [Auth Authorization Secret Manager](docs/phases/Phase7_Auth_Authorization_Secret_Manager.md) |
| 8 | [Logging Monitoring](docs/phases/Phase8_Logging_Monitoring.md) |
| 9 | [Security Hardening Error Handling](docs/phases/Phase9_Security_Hardening_Error_Handling.md) |
| 10 | [Testing Pytest](docs/phases/Phase10_Testing_Pytest.md) |
| 11 | [Dockerize](docs/phases/Phase11_Dockerize.md) |
| 12 | [Kubernetes Deployment](docs/phases/Phase12_Kubernetes_Deployment.md) |
| 13 | [Redis Advanced Scaling](docs/phases/Phase13_Redis_Advanced_Scaling.md) |

评测报告保留已有实验记录；原始 `artifacts/` 产物保存在本地，可按报告中的命令重新生成。
