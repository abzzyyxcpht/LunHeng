# openJiuwen 生态使用与贡献说明（Flagship V6）

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 Flagship V6 完整源码、openJiuwen 生态与 Benchmark 中心、经独立洁净沙箱验真的 **6 类全满贯跨领域可复用 Agentic Hub 资产**、CycloneDX 1.5 SBOM 及上游开源社区 Bug Fix 真实进展）。

---

## 一、openJiuwen 生态能力深度使用（核心业务链路全覆盖）

### 1.1 已集成的 7 项 openJiuwen 核心框架能力

论衡将 `openjiuwen`（`agent-core`）与 `WorkSwarm`（`SwarmFlow`）深度编织进规则编排、自主调查、动态重规划、安全护栏、多角色盲审、冻结 Benchmark 评测与人机自演进核心主链路，绝非文档层或演示壳层引用：

| # | openJiuwen 核心能力 | 固定版本 | 在论衡核心链路中的实际职责 | 源码可核验位置 |
| --- | --- | --- | --- | --- |
| 1 | `openjiuwen.core.foundation.llm`（`Model` / `ModelClientConfig` / `ProviderType` / `LLMApiMode`） | `0.1.19.post2` | 自主调查与模型探活统一多协议适配层，支持 OpenAI 兼容与 Anthropic 协议及 ModelArts/DeepSeek/DashScope/MiniMax 预设 | `demo/prototype/llm_bridge.py` |
| 2 | `ReActAgentEvolve`、`AbilityManager`、`LocalFunction` | `0.1.19.post2` | 轨道 B 自主证据调查员，挂载 **7 个核查 `LocalFunction`**（含接入自 `academic-citation-connector` 的 `verify_citation_metadata`）并与 V6 12 工具能力注册表对齐 | `demo/prototype/jiuwen_investigator.py`、`connector_probe.py`、`tool_registry.py` |
| 3 | `openjiuwen.core.single_agent.rail.AgentRail` | `0.1.19.post2` | 原生继承实现 `VerbatimEvidenceRail`：入口强制工具白名单与步数熔断，出口执行逐字引文绑定（隔离 `span_unbound`）、凭据脱敏、越权告警，并作为 V6 15 案例冻结集幻觉率 `0%` 的核心守卫 | `demo/prototype/jiuwen_rails.py`、`v6_benchmark_suite.py` |
| 4 | `openjiuwen.core.context_engine.ContextEngineConfig` | `0.1.19.post2` | 控制多轮工具调查上下文窗口（`max_context_message_num=24`）并在前端抽屉实时可视化上下文预算占用 | `demo/prototype/jiuwen_investigator.py` |
| 5 | `openjiuwen.core.operator.LLMCallOperator` | `0.1.19.post2` | 人机共治自演进算子：通过 4 项离线 A/B 回归门禁并经作者审阅 Diff 显式批准后，通过 `set_parameter("system_prompt", ...)` 注入审稿经验并支持一键回滚 | `demo/prototype/audit_experience.py`、`evolution_arena.py` |
| 6 | `openjiuwen.core.workflow`（`Workflow`、`WorkflowComponent`） | `0.1.19.post2` | 在 Core 工作流模式下并行编排并汇总 5 类确定性规则专家，为 V6 证据智能引擎与动态重规划 DAG 提供权威基线节点 | `demo/prototype/jiuwen_adapter.py`、`agent_orchestrator_v6.py` |
| 7 | `WorkSwarm` / `SwarmFlow`（`map_parallel` / `parallel` / `agent` / `verify` / `human` / `BudgetLedger` / WAL） | `workswarm 0.2.7` / `openjiuwen 0.1.19` | 双轨协同蜂群：确定性基线 + 4 角色异构盲审 + 逐字闸门 + `verify(Reviewer(kind='verdict'))` 一票否决反事实矩阵 + `human()` WAL 暂停/0 重复恢复 + 预算熔断 | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py`、`swarm_agentic_worker.py` |

### 1.2 使用 openJiuwen 生态能力前后的效果与效率对比（实测可核验）

下表全部数据严格来源于已留存实测回执（`holdout_manual_review.json`、`live_deepseek_e2e.json`、`plugin_verification.json`、`swarmskill_verification.json` 与 V6 15 案例冻结集 `v6_benchmark_suite.py`）：

| 核心场景与维度 | 使用生态能力前（纯规则 / 单轮提示） | 深度集成 openJiuwen 7 项能力 + V6 证据/编排引擎后（实测结果） |
| --- | --- | --- |
| **15 案例冻结集综合表现**（`v6_frozen_cases.json`） | 纯规则 V5 基线：6/15 通过，F1 **52.63%**，FPR **50.00%**，引文幻觉拦截率 **33.33%** | V6 证据智能 + 原生 `AgentRail` + 复现专家：**15/15 通过，F1 100.00%，FPR 0.00%，幻觉率 0.00%**；V6 动态规划 Agent WAL 恢复 **5/5 (100%)** |
| **语境限定词歧义消解**（CASIMIR 真实论文 `3,733` vs `1,062`） | 纯规则将同一句 `large test` 与 `small test` 误判为单样本冲突，需手工翻找 | `ReActAgentEvolve` + `LocalFunction` 自主调用 6 类工具（7 次/24 步）精确定位子集并生成 1 条逐字校验补丁（`live_deepseek_e2e.json`） |
| **引文幻觉、越权与注入防线** | 普通单轮模型易编造不存在引文、越权下达“建议录用”或受外部论文 Prompt Injection 诱导 | 原生 `AgentRail` 100% 拦截非白名单工具与 `span_unbound` 幻觉（CASIMIR 逐字绑定 **4/4**）；叠加 V6 双语 5 类注入防御（12 篇真实论文 1,498 段 **0 误报**） |
| **多角色盲审与中断恢复成本** | 人工介入补证后需整轮重跑全部角色推理，浪费令牌且多数决易抹平关键反证 | `WorkSwarm SwarmFlow` 一票否决保留分歧 + `human()` WAL 恢复 **0 次重复模型调用**（法务跨领域 7→0；CASIMIR 收敛于 `23,959 / 24,000 tokens`） |
| **团队领域经验迭代** | 手工反复改写硬编码 System Prompt，无法审计 Diff 也难以防范宽松退化 | `LLMCallOperator` + 4 项离线 A/B 回归门禁驱动防退化阻断、作者显式审签注入与一键撤回回滚 |

---

## 二、openJiuwen 生态资产贡献（6/6 洁净沙箱资产 + 上游社区 PR 实时跟踪）

### 2.1 向 Agentic Hub 沉淀的 6 类全满贯独立可复用生态资产

团队将论衡通用能力彻底解耦为 **6 类零 UI 依赖、跨领域可复用**标准 Agentic Hub 资产（完整覆盖官方全部 6 类形态：`Skill` / `Plugin` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`），均包含根级 `SKILL.md`、`icon.png`、`LICENSE`、独立离线自检脚本及打包就绪 ZIP（`demo/evidence/ecosystem/hub_packages/`），且经 `demo/tools/verify_all_ecosystem_clean.py` 在剥离 `PYTHONPATH` 与凭据环境变量的独立临时沙箱逐包解压并运行验真：**6/6 PASS、0 密钥泄露、0 禁用文件**（见 `demo/evidence/ecosystem/v5_clean_env_audit.json`）：

| # | 资产名称 | 资产类型 | 通用能力与独立外部复用价值 | 仓库目录 | 独立洁净沙箱验真回执（0 密钥） |
| --- | --- | --- | --- | --- | --- |
| 1 | **`research-source-audit`** | **Skill（技能）** | 多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI / FastMCP / Native MCP 多入口调用 | `demo/ecosystem/research-source-audit/` | `skill_verification.json` + 洁净沙箱 PASS |
| 2 | **`verbatim-evidence-rail-plugin`** | **Plugin（插件）** | 直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，2 行代码挂载至任意 ReActAgent 提供工具白名单、逐字绑定与越权阻断 | `demo/ecosystem/verbatim-evidence-rail-plugin/` | `plugin_verification.json` + 洁净沙箱 PASS |
| 3 | **`evidence-gated-review-swarm`** | **SwarmSkill（蜂群技能）** | 基于 `WorkSwarm SwarmFlow` 的五阶段双轨审核模板，经法务 MSA 合同跨领域验证（WAL 恢复 0 次重复调用） | `demo/ecosystem/evidence-gated-review-swarm/` | `swarmskill_verification.json` + 洁净沙箱 PASS |
| 4 | **`academic-citation-connector`** | **Connector（连接器）** | Crossref DOI / arXiv Atom 抗 SSRF 只读元信息核验连接器，原生导出 `LocalFunction`（已接入主调查员第 7 工具、V6 能力表与实时沙盒） | `demo/ecosystem/academic-citation-connector/` | `connector_verification.json` + 洁净沙箱 PASS |
| 5 | **`scientific-reproducibility-expert`** | **Expert（单领域专家）** | `fractions.Fraction` 有理数混淆矩阵复算、训练/测试样本守恒与泄漏检测、成对子集限定词消歧（原生导出 3 个 `LocalFunction`） | `demo/ecosystem/scientific-reproducibility-expert/` | `expert_verification.json` + 洁净沙箱 PASS |
| 6 | **`research-audit-expert-team`** | **Expert Team（专家团）** | 5 确定性计算员 + 4 盲审语义专家双轨编组规范、严格 JSON Schema 与一票否决仲裁协议 | `demo/ecosystem/research-audit-expert-team/` | `expert_team_verification.json` + 洁净沙箱 PASS |

> **Agentic Hub 发布状态诚实披露**：全部 6 套资产源码、洁净沙箱验真回执及标准 ZIP 均已**已打包 + 已独立验证**，因 `https://agentichub.openjiuwen.com/` 上架需参赛者本人账号登录上传并等待平台人工审核，当前状态如实标注为 **“待用户登录上传与平台审核”**，绝不伪装已公开发布。

### 2.2 向 `openJiuwen-ai/agent-core` 提交的 2 组上游 Bug Fix（截至 2026-12-14 实时核对）

| # | 目标仓库 | Issue / PR 链接 | 提交与校验进展（实时核对 `gh pr view`） | 问题根因与社区通用价值 |
| --- | --- | --- | --- | --- |
| 1 | `openJiuwen-ai/agent-core` | [#3728](https://github.com/openJiuwen-ai/agent-core/issues/3728) / [PR #3729](https://github.com/openJiuwen-ai/agent-core/pull/3729) | 2026-12-11 提交，**CLA 通过（`SUCCESS`）**、AI Review **零缺陷**、7/7 静态合规与 ruff 门禁通过；**实时注记**：2026-12-14 上游合入了同类 GitCode 镜像修复 `#3753`（`!4420`），致使 `#3729` 当前显示 `OPEN / DIRTY`（冲突），特如实记录，不宣称已合入。 | 将 `ConnectorPoolConfig` 与 `SessionConfig` 废弃的 Pydantic v1 `class Config` 迁移至 v2 `model_config = ConfigDict(...)`，消除导入告警并补全 `frozen`/`extra` 单元测试。 |
| 2 | `openJiuwen-ai/agent-core` | [#3730](https://github.com/openJiuwen-ai/agent-core/issues/3730) / [PR #3731](https://github.com/openJiuwen-ai/agent-core/pull/3731) | **`OPEN` / `MERGEABLE` / `license/cla: SUCCESS`**；已响应 `openjiuwen-collaboration-bot` 全部 3 项评审建议（提交 `29a8cfd`，补齐 `LogConfig` 白名单校验并通过上游 130/130 日志单测，7/7 静态合规与 ruff 门禁通过），等待社区维护者人工审阅合入。 | 修复 `DefaultLogger` 硬编码 `sys.stdout` 污染 stdio FastMCP / JSON-IPC 协议流问题，新增 `console_stream="stderr"`、`output=["stderr"]` 与 `OPENJIUWEN_LOG_STREAM=stderr`（100% 向后兼容）。 |

### 2.3 一键独立洁净环境复现与供应链安全核验

```powershell
cd demo
.\.venv\Scripts\python.exe -B -X utf8 tools\verify_all_ecosystem_clean.py
.\.venv\Scripts\python.exe -B -X utf8 tools\generate_v6_sbom.py
```
（自动在独立临时沙箱逐包验真全部 6 套 Hub ZIP 并签发 `v5_clean_env_audit.json`，同时输出 179 依赖 CycloneDX 1.5 SBOM `sbom_v6.json` 与 6/6 安全不变量回执 `security_scan_v6.json`。）
