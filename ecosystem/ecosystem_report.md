# openJiuwen 生态使用与贡献说明

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 `LunHeng-20261212` 完整源码、openJiuwen 生态中心与 4 类可复用资产）。

---

## 一、openJiuwen 生态能力深度使用（核心业务链路全覆盖）

论衡在规则工作流、联网调查、双轨蜂群和经验提示词处理中使用以下 7 组 openJiuwen 能力。各组随作者选择的运行模式启用。

| # | openJiuwen 生态能力 | 固定版本 | 在论衡核心链路中的实际职责 | 源码可核验位置 |
| --- | --- | --- | --- | --- |
| 1 | `openjiuwen.core.foundation.llm`（`Model` / `ModelClientConfig` / `ProviderType` / `LLMApiMode`） | `0.1.19.post2` | 调查员与探活的协议适配；提供多种服务的公开配置预设。历史联网回执使用 OpenCode Zen 的 OpenAI 兼容端点。 | `demo/prototype/llm_bridge.py` |
| 2 | `ReActAgentEvolve`、`AbilityManager`、`LocalFunction` | `0.1.19.post2` | 联网调查员按问题从 6 个工具中选择调用，读取证据、核对事实并可提出逐字补丁建议。 | `demo/prototype/jiuwen_investigator.py` |
| 3 | `openjiuwen.core.single_agent.rail.AgentRail` | `0.1.19.post2` | `VerbatimEvidenceRail` 限制可调用工具及步数，记录越权措辞告警。调查完成时按原段逐字核验引文，将未命中项隔离。 | `demo/prototype/jiuwen_rails.py` |
| 4 | `openjiuwen.core.context_engine.ContextEngineConfig` | `0.1.19.post2` | 设置多轮调查的上下文窗口（`max_context_message_num=24`）。调查返回后，抽屉展示运行记录中的上下文用量。 | `demo/prototype/jiuwen_investigator.py` |
| 5 | `openjiuwen.core.operator.LLMCallOperator` | `0.1.19.post2` | 人机共治自演进算子：经作者审阅 Diff 并显式批准后，通过 `set_parameter("system_prompt", ...)` 注入审稿经验并支持版本回滚 | `demo/prototype/audit_experience.py` |
| 6 | `openjiuwen.core.workflow`（`Workflow`、`WorkflowComponent`） | `0.1.19.post2` | 在 Core 工作流模式下并行执行和汇总 5 类确定性规则。各规则读取输入材料，规则工单保留复核记录。 | `demo/prototype/jiuwen_adapter.py` |
| 7 | `WorkSwarm` / `SwarmFlow` (`map_parallel` / `parallel` / `agent` / `verify` / `human` / `BudgetLedger` / WAL) | `workswarm 0.2.7` / `openjiuwen 0.1.19` | 双轨协同蜂群：确定性基线 + 4 角色盲审 + 逐字闸门 + `verify(Reviewer(kind='verdict'))` 一票否决交叉质询 + `human()` WAL 暂停/恢复 + `BudgetLedger` 令牌熔断 | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py`、`demo/prototype/swarm_agentic_worker.py` |

### 1.1 CASIMIR 个案与历史联网记录
- **规则工单**：在 CASIMIR 原稿上，确定性检查把 `3,733` 和 `1,062` 标为样本量冲突。工程复核在同一句核对到 `large test` 与 `small test` 两个不同子集，将此项记为疑似规则误报。见 `demo/evidence/real_sources/holdout_manual_review.json`。
- **一次归档模型运行**：`deepseek-v4.1-flash` 通过 OpenCode Zen 的 OpenAI 兼容端点执行调查与蜂群任务。以下为该次观察。
  1. 调查员使用全部 6 个工具，共 7 次调用、24 步轨迹；回答指出子集限定词，生成 1 条通过目标引文逐字校验的补丁建议。
  2. 护栏对 4 条候选引文核验通过 4 条，记录 0 条拒绝、0 条越权措辞告警。结果描述这次输出的引文绑定情况。
  3. 4 个角色提出 20 个候选，逐字闸门通过 20 项，3 项经质询，本次分歧数为 0。预算账本记录 23,959 / 24,000 tokens，任务经 WAL 恢复完成，留下两版历史。另有使用本地夹具检验反对意见保留和恢复流程的用例。见 `demo/evidence/subproject_a/live_deepseek_e2e.json`。

### 1.2 交互式「openJiuwen 生态与护栏攻防中心」（零密钥可体验）
- 为方便评审专家直观核验 openJiuwen 生态集成深度与护栏实效，工作台内置独立 **「openJiuwen 生态」** 视图（后端 `demo/prototype/ecosystem_telemetry.py` + `GET /api/ecosystem-telemetry` + `POST /api/rail-sandbox`）：
  1. 实时探测并展示本机 `openjiuwen 0.1.19.post2`、`WorkSwarm 0.2.7` 及全部 7 项核心 SDK 接入状态与源码定位；
  2. 提供零费用、零 API 密钥的 **`VerbatimEvidenceRail` 实时攻防演练沙盒**，直接驱动真实 `openjiuwen.core.single_agent.rail.AgentRail` 的 `before_tool_call` / `after_tool_call` / `audit_citations` / `after_invoke` 钩子，支持一键演练「引文篡改幻觉攻击（拦截 `span_unbound`）」「越权结案与录用承诺攻击」「非白名单危险工具 `shell_exec` 越狱调用攻击」；
  3. 集中呈现 4 大跨领域 Agentic Hub 资产（含离线验真状态与一键复制接入代码）及 2 组上游开源 Issue/PR 链接。

---

## 二、openJiuwen 生态资产贡献（4 类零 UI 依赖跨领域资产）

团队将论衡核心通用能力抽象剥离为 **4 类独立、零 UI 依赖、跨领域可复用**的 Agentic Hub 生态资产（均提供根级 `SKILL.md`、`icon.png`、`LICENSE` 及独立离线自检脚本，且已打包为待上传 ZIP）：

| 资产名称 | 资产类型 | 通用能力与跨领域复用价值 | 仓库目录 | 独立离线自检证据（0 密钥） |
| --- | --- | --- | --- | --- |
| **`research-source-audit`** | **Skill** | 单/多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI/FastMCP/Native MCP 调用，适用科研写作、实验审计与 CI 流水线 | `demo/ecosystem/research-source-audit/` | `demo/evidence/ecosystem/skill_verification.json`（CLI 缺陷退出 1→修复关闭 1 + FastMCP/Native MCP 逐字段一致） |
| **`verbatim-evidence-rail-plugin`** | **Plugin（插件）** | 继承 openJiuwen `AgentRail`，可挂载到兼容的 ReActAgent 并注册工具白名单和调用预算 | `demo/ecosystem/verbatim-evidence-rail-plugin/` | `demo/evidence/ecosystem/plugin_verification.json`（本地样例检验工具白名单、逐字绑定、越权告警、脱敏和上下文统计；模型服务调用 0 次） |
| **`evidence-gated-review-swarm`** | **SwarmSkill（蜂群技能）** | 可复用的 WorkSwarm 工作流，包含证据校验、交叉质询、作者关口及预算账本 | `demo/ecosystem/evidence-gated-review-swarm/` | `demo/evidence/ecosystem/swarmskill_verification.json`（企业云服务合同测试夹具，实际执行 `run_workflow`，2 条引文通过、1 条未绑定、1 条分歧保留，恢复阶段的夹具调用数为 0） |
| **`research-audit-expert-team`** | **Expert Team（专家团）** | 5 名确定性规则专家 + 4 名并行盲审语义专家双轨编组定义、JSON Schema 与一票否决治理规范 | `demo/ecosystem/research-audit-expert-team/` | `demo/evidence/ecosystem/expert_team_verification.json`（角色隔离、逐字引文约束、禁止多数决与不可自动关闭规则工单契约全通过） |

> **Agentic Hub 发布状态**：本地已备妥 4 套资产源码、离线自检记录和待上传 ZIP（`demo/ecosystem/`、`demo/evidence/ecosystem/hub_packages/`）。截至本版核对，尚无可核验的线上发布回执。

---

## 三、openJiuwen 上游开源社区真实 Issue 与 PR 贡献

在深度集成 `openjiuwen`（`agent-core`）构建论衡 MCP stdio 服务与隔离 WorkSwarm 子进程的过程中，团队在当时检出的官方 `develop` 分支（`54044cf`）上独立定位、复现并提交了 **2 组真实 Bug Fix Issue 与附带单元测试的 Pull Request**：

| # | 目标官方仓库 | Issue 链接 | Pull Request 链接 | 问题根因与社区通用价值 |
| --- | --- | --- | --- | --- |
| 1 | `openJiuwen-ai/agent-core` | [#3728](https://github.com/openJiuwen-ai/agent-core/issues/3728) | [PR #3729](https://github.com/openJiuwen-ai/agent-core/pull/3729) | **Pydantic v2 `ConfigDict` 迁移修复**：`ConnectorPoolConfig`（`connector_pool.py:101`）与 `SessionConfig`（`http_client.py:128`）仍使用已废弃的 Pydantic v1 内部 `class Config`，导致每次导入 `openjiuwen.core.foundation.llm` 触发 `PydanticDeprecatedSince20` 告警且将在 Pydantic v3 中失效。已迁移为 `model_config = ConfigDict(...)` 并补充 `frozen=True` / `extra="forbid"` / `arbitrary_types_allowed=True` 单元测试，通过 warnings-as-errors 严苛校验。 |
| 2 | `openJiuwen-ai/agent-core` | [#3730](https://github.com/openJiuwen-ai/agent-core/issues/3730) | [PR #3731](https://github.com/openJiuwen-ai/agent-core/pull/3731) | **修复 `DefaultLogger` 硬编码 `sys.stdout` 破坏 stdio MCP / JSON-IPC 协议流**：`default_impl.py:385` 硬编码 `logging.StreamHandler(stream=sys.stdout)`，导致任何基于 stdio 的 FastMCP 服务或 CLI JSON-IPC 子进程在导入 `openjiuwen` 时向 `stdout` 写入 INFO 日志并损坏 JSON-RPC 报文。新增 `_resolve_console_stream()` 支持 `console_stream="stderr"`、`output=["stderr"]` 及 `OPENJIUWEN_LOG_STREAM=stderr`（默认仍为 `stdout`，100% 向后兼容）并补充完整单元测试。 |

---

2026-12-12 核对时，两项 Issue 和两项 PR 可公开读取，两项 PR 仍为 open，尚未合并。可通过上表链接查看后续状态。

## 四、快速复用与调用示例

### 1. 2 行代码挂载 `VerbatimEvidenceRail` 插件
```python
from verbatim_evidence_rail import VerbatimEvidenceRail

rail = VerbatimEvidenceRail(paragraphs=doc_paragraphs, allowed_tools={"inspect_span"}, max_tool_calls=6)
await agent.register_rail(rail)
```

### 2. 一键复现 4 项生态资产离线自检
```powershell
cd demo
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-source-audit\scripts\verify_asset.py --repo $PWD --output evidence\ecosystem\skill_check.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\verbatim-evidence-rail-plugin\scripts\verify_plugin.py
.\.workswarm-venv\Scripts\python.exe -B -X utf8 ecosystem\evidence-gated-review-swarm\scripts\verify_swarmskill.py
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-audit-expert-team\scripts\verify_expert_team.py
```
