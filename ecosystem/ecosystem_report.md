# openJiuwen 生态使用与贡献说明

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新完整源码、openJiuwen 生态中心、**6 类全满贯跨领域可复用 Agentic Hub 资产**与 2 组已完成 CLA 签署的上游开源 Bug Fix PR）。

---

## 一、openJiuwen 生态能力深度使用（核心业务链路全覆盖）

### 1.1 已集成的 7 项 openJiuwen 核心框架能力

论衡将 `openjiuwen`（`agent-core`）与 `WorkSwarm`（`SwarmFlow`）深度编织进规则编排、自主调查、安全护栏、多角色盲审与人机自演进核心主链路，绝非文档层或演示壳层引用：

| # | openJiuwen 核心能力 | 固定版本 | 在论衡核心链路中的实际职责 | 源码可核验位置 |
| --- | --- | --- | --- | --- |
| 1 | `openjiuwen.core.foundation.llm`（`Model` / `ModelClientConfig` / `ProviderType` / `LLMApiMode`） | `0.1.19.post2` | 自主调查与模型探活的统一多协议适配层，支持 OpenAI 兼容与 Anthropic 协议及 ModelArts/DeepSeek/DashScope/MiniMax 预设 | `demo/prototype/llm_bridge.py` |
| 2 | `ReActAgentEvolve`、`AbilityManager`、`LocalFunction` | `0.1.19.post2` | 轨道 B 自主证据调查员，挂载 **7 个核查 `LocalFunction`**（含接入自 `academic-citation-connector` 的 `verify_citation_metadata`）自主查原文、复算只读事实、核验引文元信息、检索反证并签发逐字 Diff 补丁 | `demo/prototype/jiuwen_investigator.py`、`demo/prototype/connector_probe.py` |
| 3 | `openjiuwen.core.single_agent.rail.AgentRail` | `0.1.19.post2` | 原生继承实现 `VerbatimEvidenceRail`：入口强制工具白名单与步数熔断，出口执行逐字引文绑定（隔离 `span_unbound`）、凭据脱敏与越权告警 | `demo/prototype/jiuwen_rails.py` |
| 4 | `openjiuwen.core.context_engine.ContextEngineConfig` | `0.1.19.post2` | 控制多轮工具调查上下文窗口（`max_context_message_num=24`）并在前端抽屉实时可视化上下文预算占用 | `demo/prototype/jiuwen_investigator.py` |
| 5 | `openjiuwen.core.operator.LLMCallOperator` | `0.1.19.post2` | 人机共治自演进算子：经作者审阅 Diff 并显式批准后，通过 `set_parameter("system_prompt", ...)` 注入审稿经验并支持一键回滚 | `demo/prototype/audit_experience.py` |
| 6 | `openjiuwen.core.workflow`（`Workflow`、`WorkflowComponent`） | `0.1.19.post2` | 在 Core 工作流模式下并行编排并汇总 5 类确定性规则专家，维护权威规则工单与审计快照 | `demo/prototype/jiuwen_adapter.py` |
| 7 | `WorkSwarm` / `SwarmFlow`（`map_parallel` / `parallel` / `agent` / `verify` / `human` / `BudgetLedger` / WAL） | `workswarm 0.2.7` / `openjiuwen 0.1.19` | 双轨协同蜂群：确定性基线 + 4 角色盲审 + 逐字闸门 + `verify(Reviewer(kind='verdict'))` 一票否决交叉质询 + `human()` WAL 暂停/0 重复恢复 + 预算熔断 | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py`、`demo/prototype/swarm_agentic_worker.py` |

### 1.2 具体接入方式与端到端调用链路

1. **轨道 A 确定性图链路**：`POST /api/review` → `jiuwen_adapter.py` 构建 `Workflow` 有向无环图，并行执行 5 个 `WorkflowComponent`（`data` / `statistics` / `scope` / `references` / `ledger`）并输出带源码行号与 `facts_hash` 的权威工单基线。
2. **轨道 B 自主调查链路**：`POST /api/agent/investigate` → `jiuwen_investigator.py` 装配 `ReActAgentEvolve` + `ContextEngineConfig(max_context_message_num=24)` + **7 个 `LocalFunction`**（含引文连接器工具）→ `await agent.register_rail(VerbatimEvidenceRail(...))` → 经 `llm_bridge.py` 调度模型推理，出口由 `VerbatimEvidenceRail.audit_citations()` 逐字绑定校验并应用已批准的 `LLMCallOperator` 经验指引。
3. **WorkSwarm 双轨蜂群链路**：`POST /api/agentic-workflow/start` → 隔离进程 `.workswarm-venv` 运行 `run_workflow(lunheng_agentic_swarm_flow)` → `map_parallel` + `parallel/agent(BLIND_SCHEMA)` → 逐字证据闸门 → `verify()` 跨角色质询 → `human()` 写入 `journal.json.wal` 暂停；作者提交回应后经 `POST /api/agentic-workflow/respond` 原生重放 WAL 完成定向复核。

### 1.3 使用 openJiuwen 生态能力前后的效果与效率对比

下表全部对比项均严格基于已留存实测回执（`holdout_manual_review.json`、`live_deepseek_e2e.json`、`plugin_verification.json`、`swarmskill_verification.json`），不含任何未经实测的估算值：

| 核心场景与维度 | 使用生态能力前（纯确定性规则 / 普通单轮提示词） | 深度集成 openJiuwen 7 项能力后（实测可核验结果） |
| --- | --- | --- |
| **语境限定词歧义消解**（CASIMIR 真实论文 `3,733` vs `1,062`） | 纯规则引擎将同一句中的 `large test` 与 `small test` 误判为单样本量冲突，需作者手工全文翻找定位（见 `holdout_manual_review.json`） | `ReActAgentEvolve` + 6 `LocalFunction` 自主调用全部 6 类工具（7 次调用 / 24 步轨迹），精确定位子集限定词并输出 1 条通过逐字校验的修订补丁（见 `live_deepseek_e2e.json`） |
| **引文幻觉与越权防线** | 普通大模型单轮审稿易编造原文不存在的引文、擅自下达“建议直接录用”越权结论或调用越界工具 | 原生继承 `AgentRail` 的 `VerbatimEvidenceRail` 在钩子层 100% 拦截非白名单工具与越权告警；CASIMIR 联网实测引文逐字绑定 **4/4**、越权告警 **0**；法务跨领域离线验真拦截 `span_unbound` 幻觉 **1/1** |
| **多角色盲审与中断恢复成本** | 传统多轮对话脚本在人工介入补证后需整轮重跑全部角色推理，浪费令牌且多数决容易抹平关键反证 | `WorkSwarm SwarmFlow` 通过 `verify()` 保留任意 `fail` 票分歧对照，并通过 `human()` WAL 日志实现**中断恢复 0 次重复模型调用**（法务跨领域实测 Phase 1 调用 7 次 → WAL 恢复调用 **0 次**；CASIMIR 联网实测精准收敛于 `23,959 / 24,000 tokens` 预算内） |
| **团队领域经验迭代** | 人工反复手工改写硬编码 System Prompt，无变更追踪、无法审计也难以回滚 | `LLMCallOperator` 驱动经验 Diff 提案、作者显式审签注入与一键撤回回滚，且绝不回溯污染既有确定性规则工单 |

### 1.4 交互式「openJiuwen 生态与护栏攻防中心」（零密钥可现场核验）

工作台内置独立 **「openJiuwen 生态」** 视图（`demo/prototype/ecosystem_telemetry.py` + `connector_probe.py` + `benchmark_panel.py` + `GET /api/ecosystem-telemetry` + `POST /api/rail-sandbox` + `POST /api/connector-sandbox` + `GET /api/benchmark-telemetry`），评委无需配置任何 API 密钥即可：
1. 实时核验本机 `openjiuwen 0.1.19.post2`、`WorkSwarm 0.2.7` 与全部 7 项核心 SDK 接入态；
2. 零费用现场驱动真实 `VerbatimEvidenceRail` 攻防沙盒（引文篡改/越权结案/工具越狱）与 **`AcademicCitationConnector` 实时抗 SSRF / DOI / arXiv 核验沙盒**；
3. 通过内置 **12 步实测 `deepseek-v4.1-flash` ReAct 轨迹交互回放器** 逐帧核验真实联网工具调用、护栏审计与 WAL 闭环，并浏览全部 **6 类全满贯 Agentic Hub 跨领域资产**离线自检状态与 2 组上游开源 PR 页面。

---

## 二、openJiuwen 生态资产贡献（6 类全满贯零 UI 跨领域资产 + 2 组上游 PR）

### 2.1 向 Agentic Hub 沉淀的 6 类全满贯独立可复用生态资产

团队将论衡通用能力彻底解耦为 **6 类零 UI 依赖、跨领域可复用**的标准 Agentic Hub 资产——**完整覆盖大赛指南第 3.2 节列举的全部 6 类资产形态**（`Skill` / `Plugin` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`），均包含根级 `SKILL.md`、`icon.png`、`LICENSE`、独立离线自检脚本及打包就绪的上传 ZIP（位于 `demo/evidence/ecosystem/hub_packages/`）：

| # | 资产名称 | 资产类型 | 通用能力与跨领域复用价值 | 仓库目录 | 独立离线自检回执（0 密钥） |
| --- | --- | --- | --- | --- | --- |
| 1 | **`research-source-audit`** | **Skill（技能）** | 单/多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI / FastMCP / Native MCP 多入口调用，适用科研写作、实验审计与 CI 流水线 | `demo/ecosystem/research-source-audit/` | `demo/evidence/ecosystem/skill_verification.json`（CLI 缺陷退出 1 → 修复关闭 1；FastMCP / Native MCP 逐字段一致） |
| 2 | **`verbatim-evidence-rail-plugin`** | **Plugin（插件）** | 直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，可两行代码挂载至任意兼容 ReActAgent，提供工具白名单、步数熔断、逐字引文校验、密钥脱敏与越权拦截 | `demo/ecosystem/verbatim-evidence-rail-plugin/` | `demo/evidence/ecosystem/plugin_verification.json`（离线全量覆盖白名单、逐字绑定、越权告警、脱敏与上下文追踪；模型调用 0 次） |
| 3 | **`evidence-gated-review-swarm`** | **SwarmSkill（蜂群技能）** | 基于 `WorkSwarm SwarmFlow` 的通用五阶段双轨审核模板（确定性基线 + 并行盲审 + 逐字闸门 + 一票否决 + WAL 暂停恢复 + 预算账本），适用于法务、金融、科研、合规等高风险文档复审 | `demo/ecosystem/evidence-gated-review-swarm/` | `demo/evidence/ecosystem/swarmskill_verification.json`（企业云服务 MSA 法务合同跨领域实测：2 项通过、1 项 `span_unbound` 拦截、1 项分歧保留、WAL 恢复模型调用 **0 次**） |
| 4 | **`academic-citation-connector`** | **Connector（连接器）** | 面向 Crossref DOI 与 arXiv Atom API 的零幻觉学术文献元信息核验连接器：域名白名单抗 SSRF、标题/作者/年份交叉比对、诚实标注 `full_text_status=unverified`、原生导出 `openjiuwen.core.foundation.tool.LocalFunction`（**已直接接入主调查员第 7 工具与生态中心实时沙盒**） | `demo/ecosystem/academic-citation-connector/` | `demo/evidence/ecosystem/connector_verification.json`（Crossref 匹配/年份错配/抗 SSRF 拦截、arXiv Atom 解析、批量核验与原生 `LocalFunction.invoke()` 全通过；外部请求 0 次） |
| 5 | **`scientific-reproducibility-expert`** | **Expert（单领域专家）** | 独立科研可复现性审查专家：基于 `fractions.Fraction` 有理数精确复算混淆矩阵与指标精度区间、训练/测试样本守恒与泄漏检测、成对子集限定词消歧（精准化解 CASIMIR `large/small` 误报），原生导出 3 个 `LocalFunction` 与完整专家配置 | `demo/ecosystem/scientific-reproducibility-expert/` | `demo/evidence/ecosystem/expert_verification.json`（混淆矩阵精确复算与误差检出、样本守恒与泄漏检测、CASIMIR 子集消歧与 3 个 `LocalFunction.invoke()` 全通过；外部请求 0 次） |
| 6 | **`research-audit-expert-team`** | **Expert Team（专家团）** | 5 名确定性计算审查员 + 4 名并行盲审语义专家双轨专家团编组规范、严格 JSON Schema 与一票否决仲裁协议 | `demo/ecosystem/research-audit-expert-team/` | `demo/evidence/ecosystem/expert_team_verification.json`（角色隔离、逐字引文约束、禁止多数决与不可自动关闭规则工单契约全部通过） |

> **Agentic Hub 发布状态说明**：全部 6 套资产源码、离线自检回执及标准上传包均已随仓库就绪（`demo/ecosystem/` 与 `demo/evidence/ecosystem/hub_packages/`）。截至本版封装核对，尚无可公开查询的线上 Hub 审核发布回执链接，按大赛规范如实标注并提供完整可运行源码与离线验真证明。

### 2.2 向 openJiuwen 上游社区提交的 2 组真实 Bug Fix Issue 与 PR

在集成 `openjiuwen`（`agent-core`）开发论衡 FastMCP stdio 服务与隔离 WorkSwarm 子进程期间，团队在官方 `develop` 分支（`54044cf`）上独立定位、复现并提交了 **2 组真实 Bug Fix Issue 与含完整单元测试的 Pull Request**：

| # | 目标官方仓库 | Issue 链接 | Pull Request 链接 | 问题根因与社区通用价值 |
| --- | --- | --- | --- | --- |
| 1 | `openJiuwen-ai/agent-core` | [#3728](https://github.com/openJiuwen-ai/agent-core/issues/3728) | [PR #3729](https://github.com/openJiuwen-ai/agent-core/pull/3729) | **Pydantic v2 `ConfigDict` 迁移修复**：`ConnectorPoolConfig`（`connector_pool.py:101`）与 `SessionConfig`（`http_client.py:128`）仍使用已废弃的 Pydantic v1 内部 `class Config`，每次导入 `openjiuwen.core.foundation.llm` 均触发 `PydanticDeprecatedSince20` 告警且将在 Pydantic v3 失效。迁移至 `model_config = ConfigDict(...)` 并补充 `frozen=True` / `extra="forbid"` / `arbitrary_types_allowed=True` 单元测试，通过 warnings-as-errors 校验。 |
| 2 | `openJiuwen-ai/agent-core` | [#3730](https://github.com/openJiuwen-ai/agent-core/issues/3730) | [PR #3731](https://github.com/openJiuwen-ai/agent-core/pull/3731) | **修复 `DefaultLogger` 硬编码 `sys.stdout` 破坏 stdio MCP / JSON-IPC 协议流**：`default_impl.py:385` 硬编码 `logging.StreamHandler(stream=sys.stdout)`，导致任何基于 stdio 的 FastMCP 服务或 CLI JSON-IPC 子进程在导入 `openjiuwen` 时污染 `stdout` 并破坏 JSON-RPC 帧。新增 `_resolve_console_stream()` 支持 `console_stream="stderr"`、`output=["stderr"]` 及 `OPENJIUWEN_LOG_STREAM=stderr`（默认保持 `stdout` 100% 向后兼容）并补充完整单元测试。 |

> 核对状态：2 组 Issue 与 PR 均公开可查，**均已完成官方 CLA 签署（`license/cla: SUCCESS`）并处于 `Ready for review` 正式待审状态**；在官方 `openjiuwen-collaboration-bot` 自动门禁中，两项 PR 均通过全部 7 项代码质量与合规检查（静态检查 ✅、禁用词扫描 ✅、防投毒检查 ✅、开源合规 ✅、ruff codecheck ✅、Issue 关联 ✅、PR Size ✅），其中 PR `#3729` AI Review 零缺陷通过，PR `#3731` 已响应机器人全部 3 项评审意见补充 `LogConfig` 配置白名单并通过上游 130 项日志单元测试（提交 `29a8cfd`）。可通过上述 GitHub 链接实时跟踪合并进展。

### 2.3 开发者快速复用与一键离线验真示例

#### 示例 A：2 行代码挂载 `VerbatimEvidenceRail` 插件
```python
from verbatim_evidence_rail import VerbatimEvidenceRail

rail = VerbatimEvidenceRail(paragraphs=doc_paragraphs, allowed_tools={"inspect_span"}, max_tool_calls=6)
await agent.register_rail(rail)
```

#### 示例 B：为任意 `openjiuwen` Agent 挂载 `AcademicCitationConnector`
```python
from academic_citation_connector import build_openjiuwen_tools

for tool in build_openjiuwen_tools():
    agent.ability_manager.add_ability(tool)  # 自动注册 verify_doi_metadata 与 verify_arxiv_metadata
```

#### 示例 C：一键复现全部 6 项生态资产离线自检（0 密钥）
```powershell
cd demo
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-source-audit\scripts\verify_asset.py --repo $PWD --output evidence\ecosystem\skill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\verbatim-evidence-rail-plugin\scripts\verify_plugin.py --output evidence\ecosystem\plugin_verification.json
.\.workswarm-venv\Scripts\python.exe -B -X utf8 ecosystem\evidence-gated-review-swarm\scripts\verify_swarmskill.py --output evidence\ecosystem\swarmskill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\academic-citation-connector\scripts\verify_connector.py --output evidence\ecosystem\connector_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\scientific-reproducibility-expert\scripts\verify_expert.py --output evidence\ecosystem\expert_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-audit-expert-team\scripts\verify_expert_team.py --output evidence\ecosystem\expert_team_verification.json
```
