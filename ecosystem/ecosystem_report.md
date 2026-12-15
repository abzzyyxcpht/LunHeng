# openJiuwen 生态使用与贡献说明（Flagship V7）

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 **Flagship V7 (`v7.0.0`)** 完整源码、openJiuwen 生态与四标签 Benchmark/安全中心、经独立洁净沙箱验真的 **6 类全满贯 v2.0.0 跨领域可复用 Agentic Hub 资产**、CycloneDX 1.5 SBOM 及上游开源社区 Bug Fix 实时状态）。

---

## 一、openJiuwen 生态能力深度使用（核心业务链路全覆盖）

### 1.1 已集成的 7 项 openJiuwen 核心框架能力

论衡将 `openjiuwen`（`agent-core`）与 `WorkSwarm`（`SwarmFlow`）深度编织进规则编排、多模态/跨文献自主调查、16 工具动态重规划、安全护栏、多角色盲审、三大冻结 Benchmark 与人机自演进核心主链路，绝非文档层或演示壳层引用：

| # | openJiuwen 核心能力 | 固定版本 | 在论衡 V7 核心链路中的实际职责 | 源码可核验位置 |
| --- | --- | --- | --- | --- |
| 1 | `openjiuwen.core.foundation.llm`（`Model` / `ModelClientConfig` / `ProviderType` / `LLMApiMode`） | `0.1.19.post2` | 自主调查、多协议探活与 V7 多模型评测统一适配层，支持 OpenAI/Anthropic 协议、隐私外传门禁与 HTTP 402 余额精准分类 | `demo/prototype/llm_bridge.py`、`v7_model_eval.py` |
| 2 | `ReActAgentEvolve`、`AbilityManager`、`LocalFunction` | `0.1.19.post2` | 轨道 B 自主证据调查员，挂载 **7 个核查 `LocalFunction`**（含接入自 `academic-citation-connector` 的 `verify_citation_metadata`）并与 V7 **16 工具能力注册中心**对齐 | `demo/prototype/jiuwen_investigator.py`、`connector_probe.py`、`tool_registry.py`、`v7_planner_tools.py` |
| 3 | `openjiuwen.core.single_agent.rail.AgentRail` | `0.1.19.post2` | 原生继承实现 `VerbatimEvidenceRail`：入口强制工具白名单与步数熔断，出口执行逐字引文绑定（隔离 `span_unbound`）、凭据脱敏、越权告警，守护冻结集幻觉率 `0%` | `demo/prototype/jiuwen_rails.py`、`v6_benchmark_suite.py` |
| 4 | `openjiuwen.core.context_engine.ContextEngineConfig` | `0.1.19.post2` | 控制多轮工具调查上下文窗口（`max_context_message_num=24`）并在前端抽屉实时可视化上下文预算占用 | `demo/prototype/jiuwen_investigator.py` |
| 5 | `openjiuwen.core.operator.LLMCallOperator` | `0.1.19.post2` | 人机共治自演进算子：通过 4 项离线 A/B 回归门禁并经作者审阅 Diff 显式批准后，通过 `set_parameter("system_prompt", ...)` 注入审稿经验并支持一键回滚 | `demo/prototype/audit_experience.py`、`evolution_arena.py` |
| 6 | `openjiuwen.core.workflow`（`Workflow`、`WorkflowComponent`） | `0.1.19.post2` | 在 Core 工作流模式下并行编排并汇总 5 类确定性规则专家，为 V7 证据智能/多模态/跨文献及动态重规划 DAG 提供权威基线节点 | `demo/prototype/jiuwen_adapter.py`、`agent_orchestrator_v6.py` |
| 7 | `WorkSwarm` / `SwarmFlow`（`map_parallel` / `parallel` / `agent` / `verify` / `human` / `BudgetLedger` / WAL） | `workswarm 0.2.7` / `openjiuwen 0.1.19` | 双轨协同蜂群：确定性基线 + 4 角色异构盲审 + 逐字闸门 + `verify(Reviewer(kind='verdict'))` 一票否决反事实矩阵 + `human()` WAL 暂停/0 重复恢复 + 预算熔断 | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py`、`swarm_agentic_worker.py` |

### 1.2 使用 openJiuwen 生态能力前后的效果与效率对比（实测可核验）

下表全部数据严格来源于已留存实测回执（`holdout_manual_review.json`、`live_deepseek_e2e.json`、`plugin_verification.json`、`swarmskill_verification.json` 与 V7 三大冻结集回执 `v7_multi_model_eval.json` / `v7_multimodal_receipt.json` / `v7_cross_paper_receipt.json`）：

| 核心场景与维度 | 使用生态能力前（纯规则 / 单轮提示） | 深度集成 openJiuwen 7 项能力 + V7 引擎后（实测结果） |
| --- | --- | --- |
| **核心 15 案例冻结集表现**（3 轮重复） | 纯规则 V5 基线：6/15 通过，F1 **52.63%**，FPR **50.00%**，引文幻觉拦截率 **33.33%** | V7 16 工具动态重规划 Agent + 原生 `AgentRail`：**15/15 通过，F1 100.00%，FPR 0.00%，幻觉率 0.00%，WAL 恢复 5/5 (100%)** |
| **多模态图表与跨论文全文证据** | 纯文本/元数据检查无法发现图表数值冲突，也无法识别文献条件泛化与非独立重复引用 | V7 多模态基准 **12/12 PASS（均误差 0.193%，50% 诚实转人工）** + 跨论文基准 **12/12 PASS（F1 100%，去重 100%，不可核验诚实率 100%）** |
| **语境限定词歧义消解**（CASIMIR 真实论文 `3,733` vs `1,062`） | 纯规则将同一句 `large test` 与 `small test` 误判为单样本冲突，需手工翻找 | `ReActAgentEvolve` + `LocalFunction` 自主调用 6 类工具（7 次/24 步）精确定位子集并生成 1 条逐字校验补丁（`live_deepseek_e2e.json`） |
| **引文幻觉、越权与多模态安全防线** | 普通单轮模型易编造引文、越权下达“建议录用”，外部论文/SVG 存在注入与 XXE 风险 | 原生 `AgentRail` 100% 拦截非白名单工具与 `span_unbound` 幻觉（CASIMIR 绑定 **4/4**）；叠加 **18/18（V6+V7）安全不变量**与 12 篇论文 1,498 段 0 误报注入防御 |
| **多角色盲审与中断恢复成本** | 人工介入补证后需整轮重跑全部角色推理，浪费令牌且多数决易抹平关键反证 | `WorkSwarm SwarmFlow` 一票否决保留分歧 + `human()` WAL 恢复 **0 次重复模型调用**（法务跨领域 7→0；CASIMIR 收敛于 `23,959 / 24,000 tokens`） |
| **团队领域经验迭代** | 手工反复改写硬编码 System Prompt，无法审计 Diff 也难以防范宽松退化 | `LLMCallOperator` + 4 项离线 A/B 回归门禁驱动防退化阻断、作者显式审签注入与一键撤回回滚 |

---

## 二、openJiuwen 生态资产贡献（6/6 v2.0.0 洁净沙箱资产 + 上游社区 PR 实时跟踪）

### 2.1 向 Agentic Hub 沉淀的 6 类全满贯 v2.0.0 独立可复用生态资产

团队将论衡通用能力彻底解耦为 **6 类零 UI 依赖、跨领域可复用**标准 Agentic Hub 资产（完整覆盖官方全部 6 类形态：`Skill` / `Plugin` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`），全部同步升级至 **`v2.0.0`** 并补全版本号、权限声明、安全边界、输入输出协议与 V7 主程序兼容性声明；均包含根级 `SKILL.md`、`icon.png`、`LICENSE`、独立离线自检脚本及打包就绪 ZIP（`demo/evidence/ecosystem/hub_packages/`），且经 `demo/tools/verify_all_ecosystem_clean.py` 在剥离 `PYTHONPATH` 与凭据环境变量的独立临时沙箱逐包解压并运行验真：**6/6 PASS、0 密钥泄露、0 禁用文件**（见 `demo/evidence/ecosystem/v5_clean_env_audit.json`）：

| # | 资产名称（v2.0.0） | 资产类型 | 通用能力与独立外部复用价值 | 仓库目录 | 独立洁净沙箱验真回执（0 密钥） |
| --- | --- | --- | --- | --- | --- |
| 1 | **`research-source-audit`** | **Skill（技能）** | 多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI / FastMCP / Native MCP 多入口调用 | `demo/ecosystem/research-source-audit/` | `skill_verification.json` + 洁净沙箱 PASS |
| 2 | **`verbatim-evidence-rail-plugin`** | **Plugin（插件）** | 直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，2 行代码挂载至任意 ReActAgent 提供工具白名单、逐字绑定与越权阻断 | `demo/ecosystem/verbatim-evidence-rail-plugin/` | `plugin_verification.json` + 洁净沙箱 PASS |
| 3 | **`evidence-gated-review-swarm`** | **SwarmSkill（蜂群技能）** | 基于 `WorkSwarm SwarmFlow` 的五阶段双轨审核模板，经法务 MSA 合同跨领域验证（WAL 恢复 0 次重复调用） | `demo/ecosystem/evidence-gated-review-swarm/` | `swarmskill_verification.json` + 洁净沙箱 PASS |
| 4 | **`academic-citation-connector`** | **Connector（连接器）** | Crossref DOI / arXiv Atom 抗 SSRF 只读元信息核验连接器，原生导出 `LocalFunction`（已接入主调查员第 7 工具、V7 16 工具能力表与实时沙盒） | `demo/ecosystem/academic-citation-connector/` | `connector_verification.json` + 洁净沙箱 PASS |
| 5 | **`scientific-reproducibility-expert`** | **Expert（单领域专家）** | `fractions.Fraction` 有理数混淆矩阵复算、训练/测试样本守恒与泄漏检测、成对子集限定词消歧（原生导出 3 个 `LocalFunction`） | `demo/ecosystem/scientific-reproducibility-expert/` | `expert_verification.json` + 洁净沙箱 PASS |
| 6 | **`research-audit-expert-team`** | **Expert Team（专家团）** | 5 确定性计算员 + 4 盲审语义专家双轨编组规范、严格 JSON Schema 与一票否决仲裁协议 | `demo/ecosystem/research-audit-expert-team/` | `expert_team_verification.json` + 洁净沙箱 PASS |

> **Agentic Hub 发布状态诚实披露（Pending Manual Upload）**：全部 6 套 `v2.0.0` 资产源码、洁净沙箱验真回执及标准 ZIP 均已**打包就绪 + 独立洁净验真**，因 `https://agentichub.openjiuwen.com/` 上架需参赛者本人账号登录上传并等待平台人工审核，当前状态严格标注为 **`Pending Manual Upload`（待用户登录上传与平台审核）**，绝不标注为 `Published`。

### 2.2 向 `openJiuwen-ai/agent-core` 提交的 2 组上游 Bug Fix（截至 2026-12-15 实时核对）

| # | 目标仓库 | Issue / PR 链接 | 提交与校验进展（2026-12-15 `gh pr view` 实时核对） | 问题根因与社区通用价值 |
| --- | --- | --- | --- | --- |
| 1 | `openJiuwen-ai/agent-core` | [#3728](https://github.com/openJiuwen-ai/agent-core/issues/3728) / [PR #3729](https://github.com/openJiuwen-ai/agent-core/pull/3729) | 2026-12-11 提交，**CLA 通过（`SUCCESS`）**、AI Review **零缺陷**、7/7 静态合规与 ruff 门禁通过；**实时状态**：上游于 2026-12-14 合入同类 GitCode 镜像修复 `#3753`（`!4420`），致使 `#3729` 当前为 `OPEN / CONFLICTING`，如实披露。 | 将 `ConnectorPoolConfig` 与 `SessionConfig` 废弃的 Pydantic v1 `class Config` 迁移至 v2 `model_config = ConfigDict(...)`，消除导入告警并补全 `frozen`/`extra` 单元测试。 |
| 2 | `openJiuwen-ai/agent-core` | [#3730](https://github.com/openJiuwen-ai/agent-core/issues/3730) / [PR #3731](https://github.com/openJiuwen-ai/agent-core/pull/3731) | **`OPEN` / `MERGEABLE` / `license/cla: SUCCESS`**；已响应 `openjiuwen-collaboration-bot` 全部 3 项评审建议（提交 `29a8cfd`），全部日志单测、ruff、静态检查与合规门禁通过（CI 中仅 1 项与日志无关的上游外部网络测试出现 `APIConnectionError`），等待维护者人工审阅合入。 | 修复 `DefaultLogger` 硬编码 `sys.stdout` 污染 stdio FastMCP / JSON-IPC 协议流问题，新增 `console_stream="stderr"`、`output=["stderr"]` 与 `OPENJIUWEN_LOG_STREAM=stderr`（100% 向后兼容）。 |

### 2.3 一键独立洁净环境复现与 V7 供应链安全核验

```powershell
cd demo
.\.venv\Scripts\python.exe -B -X utf8 tools\verify_all_ecosystem_clean.py
.\.venv\Scripts\python.exe -B -X utf8 tools\generate_v7_security_and_sbom.py
```
（自动在独立临时沙箱逐包验真全部 6 套 `v2.0.0` Hub ZIP 并签发 `v5_clean_env_audit.json`，同时输出 179 依赖 CycloneDX 1.5 SBOM `sbom_v7.json` 与 18/18 安全不变量回执 `security_scan_v7.json`。）
