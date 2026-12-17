# 《论衡 LunHeng》V8.0 Round 3 — openJiuwen 生态深度集成与贡献审计报告

- **自动取证脚本**：`demo/tools/audit_v8_round3_ecosystem.py`
- **原始实测回执**：`release/V8-Round3/validation/v8-round3-ecosystem-receipt.json`
- **生态资产发布目录**：`release/V8-Round3/ecosystem_hub_packages/`（共 7 个洁净沙盒自检通过的 ZIP 包）

---

## 一、openJiuwen 核心生态真实使用取证（非概念图、非空引用）

### 1.1 `openjiuwen.core` (`0.1.19.post2`) — 17 个生产与测试源文件实时调用

经 AST 静态扫描与运行时动态探针联合核验，**8/8 个核心子模块真实导入并工作于主链路**：
- `openjiuwen.core.workflow`（`Workflow`, `WorkflowCard`, `WorkflowComponent`, `Start`, `End`, `create_workflow_session`）：承载 `jiuwen_adapter.py`、`jiuwen_semantic.py`、`jiuwen_counterevidence.py`、`jiuwen_expert_panel.py` 4 条核心 DAG 工作流（实测 `live_workflow_mode="openjiuwen-workflow"`, `6` 执行步骤）。
- `openjiuwen.core.single_agent` & `openjiuwen.core.context_engine`（`ReActAgentEvolve`, `AgentCard`, `ReActAgentConfig`, `ContextEngineConfig`, `create_agent_session`）：驱动 `jiuwen_investigator.py` 自主科研调查员与 7 个原生 `LocalFunction` 工具。
- `openjiuwen.core.single_agent.rail`（`AgentRail`, `AgentCallbackContext`, `InvokeInputs`, `ToolCallInputs`, `ModelCallInputs`）：`jiuwen_rails.py` 中的 `VerbatimEvidenceRail` **原生继承 `AgentRail`**，在框架回调层拦截逐字幻觉（`span_unbound`）、执行工具白名单、预算上限与权限边界。
- `openjiuwen.core.foundation.tool`（`LocalFunction`, `ToolCard`）：为调查员、`AcademicCitationConnector` 及新增第 7 项 V8 Skill 导出原生工具。
- `openjiuwen.core.foundation.llm`（`Model`, `ModelClientConfig`, `ModelRequestConfig`, `ProviderType`, `LLMApiMode`）：`llm_bridge.py` 统一桥接多厂商模型（ModelArts / DeepSeek / Qwen / OpenAI / Anthropic）。
- `openjiuwen.core.operator.llm_call`（`LLMCallOperator`）：`audit_experience.py` 实现作者审批驱动的提示词受控自演进与安全回滚。
- `openjiuwen.core.common.logging.log_config`（`configure_log_config`）：`privacy_logging.py` 配置隐私安全日志流。

### 1.2 `WorkSwarm` (`0.2.7`) 与 `FastMCP` (`3.4.9`) / Native MCP 对等

- **WorkSwarm**：`swarm_agentic_worker.py` 与 `swarm_worker.py` 真实调用 `openjiuwen.agent_teams.workflow.engine.{runner, backends, budget, errors, progress}` 实现多角色并行盲审、`verify()` 一票否决交叉质询、`BudgetLedger` 熔断与 `human()` WAL 暂停恢复。
- **MCP 双通道对等**：FastMCP `3.4.9` 与 Native stdio MCP 实现 **6/6 工具 100% 对等**。
- **声明式能力注册与专家协作**：`ToolCapabilityRegistry` 声明式注册 **16 个工具** 并提供 Kahn DAG 环检测，支撑 V8 **7 类科研专家**协同编排。

---

## 二、7 套 openJiuwen Agentic Hub 可复用生态资产（7/7 洁净沙盒自检 PASS）

全部 7 个独立 ZIP 包已通过 CRC 校验、恶意路径扫描、敏感凭据扫描（**0 泄露**）并在完全隔离的临时沙盒中运行内置 `scripts/verify_*.py` 全部退出码 `0`。**所有 7 套资产当前均诚实标记为 `Pending Manual Upload`（待团队登录 Agentic Hub 手动上传），绝不伪造已上架状态。**

| 上传建议顺序 | 资产 ID | 资产类型 | 版本 | 大小 (Bytes) | ZIP SHA-256（前 16 位） | 沙盒验证结论 | 当前线上状态 |
|---:|---|---|---|---:|---|---|---|
| 1 | `verbatim-evidence-rail-plugin` | **Plugin** | 2.0.0 | 103,563 | `1c5753c1841c3f6d` | `ok=True`, `inherits_openjiuwen_agent_rail=True` | `Pending Manual Upload` |
| 2 | `research-source-audit` | **Skill** | 2.0.0 | 99,400 | `c5d6986201a50835` | CLI / FastMCP / Native MCP 3 端一致 | `Pending Manual Upload` |
| 3 | `scientific-quality-v2-skill` *(V8 新增第 7 资产)* | **Skill** | **1.0.0** | 101,330 | `c1e0c6d90a26e47d` | 5 学科 / A-B-C 统计 / 3 原生 `LocalFunction` 工具导出 / 模型审批拦截 | `Pending Manual Upload` |
| 4 | `evidence-gated-review-swarm` | **SwarmSkill** | 2.0.0 | 99,402 | `c81e3a4a280a5870` | WorkSwarm 盲审 + 一票否决 + WAL 恢复 0 重复调用 | `Pending Manual Upload` |
| 5 | `academic-citation-connector` | **Connector** | 2.0.0 | 103,543 | `038081d9ae370a2a` | 5 级权限 + 防 SSRF + 不绕过付费墙 | `Pending Manual Upload` |
| 6 | `scientific-reproducibility-expert` | **Expert** | 2.0.0 | 111,653 | `51a0cddcd8e4d7bc` | 混淆矩阵有理数复算 + 划分守恒 + 8 维复现检查 | `Pending Manual Upload` |
| 7 | `research-audit-expert-team` | **Expert Team** | 2.0.0 | 95,264 | `2e8882fce0d32618` | 5 轨道 A + 4 轨道 B 双轨专家团一票否决 | `Pending Manual Upload` |

---

## 三、上游开源社区贡献实时只读核查（严格不越权推送 / 不代签 CLA）

> 核查时间：`2026-12-17T14:18:17Z` · 查询模式：只读公开 GitHub 检查（写操作 = `0`）。

| 上游仓库与目标 | 当前状态 | CLA 签署状态 | 说明与需人工确认动作 |
|---|---|---|---|
| `openJiuwen-ai/agent-core` **Issue #3730** & **PR #3731** (`fix(logging): support configurable console_stream (stdout/stderr) in DefaultLogger`) | `open`, `merged=False` | **`pending_signature` (`not_signed`)** | 解决 `DefaultLogger` 硬编码输出到 `sys.stdout` 污染 stdio MCP / JSON-RPC 流的问题；**需作者本人前往 CLA Assistant 完成个人 CLA 签署并点击 Recheck** 后触发 CI 合并流程 |
| `openJiuwen-ai/agent-core` **Issue #3728** & **PR #3729** (`fix(common/clients): migrate Pydantic v1 inner class Config to ConfigDict`) | `open`, `merged=False` | **`pending_signature` (`not_signed`)** | 修复本次 26 套回归中仍可见的 2 条 `PydanticDeprecatedSince20` 告警根因；同需作者本人确认 CLA 签署状态并跟进维护者评审 |
| `openJiuwen-ai/jiuwenswarm`（官方智能体应用代码仓） | `Apache-2.0`, 默认分支 `develop` | — | 已完成只读协议与结构核对；若后续向官方应用仓提交应用 PR，须先由作者本人审阅协议与 CLA 后再推送 |
