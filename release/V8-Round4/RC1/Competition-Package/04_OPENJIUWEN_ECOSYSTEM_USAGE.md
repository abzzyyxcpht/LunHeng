# 04｜openJiuwen 生态真实使用说明

本说明直接对应《论衡》源码中的真实调用点，便于评委在代码审查时逐文件核验。

---

## 1. openJiuwen Agent Core (`openjiuwen 0.1.19.post2`)

| 模块 / 接口 | 论衡源码文件 | 实际作用 |
|---|---|---|
| `openjiuwen.core.workflow` (`Workflow` / `WorkflowComponent` / `Start` / `End`) | `demo/prototype/jiuwen_adapter.py`<br>`demo/prototype/jiuwen_semantic.py`<br>`demo/prototype/jiuwen_counterevidence.py` | 编排科研语义分析、反证检索与跨步骤证据流 |
| `openjiuwen.core.single_agent.rail.AgentRail` | `demo/prototype/jiuwen_rails.py`<br>`demo/ecosystem/verbatim-evidence-rail-plugin/` | 继承扩展 `VerbatimEvidenceRail`，在工具调用前后实施逐字引文校验、工具白名单、预算封顶与脱敏 |
| `openjiuwen.core.foundation.tool.LocalFunction` | `demo/prototype/jiuwen_investigator.py`<br>`demo/ecosystem/scientific-quality-v2-skill/`<br>`demo/ecosystem/scientific-reproducibility-expert/` | 将科研规则审计、有理数复算、8 维复现性检查封装为 `openjiuwen` 原生工具 |
| `openjiuwen.core.common.logging.log_config.configure_log_config` | `demo/prototype/privacy_logging.py` | 控制框架日志输出，保障 stdio MCP 与 JSON-IPC 通道纯净 |
| `ProviderType` 异构模型适配 | `demo/prototype/model_resilience_v4.py`<br>`demo/prototype/llm_bridge.py` | 将 Anthropic / DashScope / DeepSeek / MiniMax / ModelArts / OpenAI-Compatible 统一纳入网关契约 |

---

## 2. WorkSwarm / `SwarmFlow` (`workswarm 0.2.7` + `openjiuwen 0.1.19`)

- **流程定义**：`demo/prototype/swarmflow/lunheng_review_flow.py`（基于 `swarmflow` 的 `map_parallel`、`phase`、`human`、`verify` 与 WAL 日志）
- **隔离子进程执行器**：`demo/prototype/jiuwen_swarm.py`、`demo/prototype/swarm_worker.py`、`demo/prototype/swarm_agentic_worker.py`
- **环境自动探测**：RC1 支持零环境变量自动识别打包版 `runtime/python.exe` 与源码区 `.workswarm-venv`（实测 `available: True`，`workswarm 0.2.7` / `openjiuwen 0.1.19`）。

---

## 3. FastMCP & Native stdio MCP 双协议服务

- **实现文件**：`demo/prototype/mcp_service.py`、`demo/prototype/cli.py`
- **暴露工具（6 个确定性科研审计工具）**：
  1. `lunheng_check_data_integrity`
  2. `lunheng_check_statistics`
  3. `lunheng_check_claim_scope`
  4. `lunheng_check_references`
  5. `lunheng_check_numeric_consistency`
  6. `lunheng_compute_facts`
- **一致性验证**：`test_v5_cli_mcp_parity.py` 实测 CLI、FastMCP 与 Native MCP 输出逐字一致。
