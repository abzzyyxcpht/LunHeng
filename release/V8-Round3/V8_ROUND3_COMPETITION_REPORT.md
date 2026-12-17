# 《论衡 LunHeng》V8.0 Round 3 — openJiuwen 智能体创新大赛复赛评审价值报告

- **参赛作品**：《论衡 LunHeng》— 面向科研作者的 AI 原生科研证据核查、动态多专家独立反证与投稿就绪智能工作空间
- **参赛阶段**：openJiuwen 智能体创新大赛复赛 DEMO 评审冲刺（基于 V7.0.0 正式提交包持续演进之 V8.0 Round 3 版本）
- **核心架构呼应**：深度践行 openJiuwen **HyperAgent / AgentOS** 理念——突破“你问一句、它答一句”的一次性聊天助手局限，打造**长期运行、任务驱动、边界可控、持续沉淀经验的科研数字主体**。

---

## 一、对照大赛四大评审维度（30 + 30 + 20 + 20 = 100 分）的实证映射

### 维度一：Agent 创新与应用价值（30 分）

1. **真实科研刚需与完整闭环**：覆盖科研作者投稿前与返修阶段的完整生命链——`长论文导入解析 → 5 大学科规则包深度质检 → 11 项研究设计 & A/B/C 统计 & 6 级主张边界 → 11 类多模态图表溯源 → 8 层跨论文证据网络 → 7 类动态专家协同与五阶段独立反证 → 11 态工单 V2 → 科学修订影响图与定向增量复核 → 项目级隔离决策记忆 → 投稿就绪智能与可审计报告`。
2. **超越传统软件与普通 LLM 对话的实质差异**：
   - **不盲从、不迎合**：模型/系统永不可关闭工单（HTTP 403）、仅口头回复未改正文强制维持 `Unresolved`、绝不预测录用概率（`predicts_acceptance=False`）；
   - **反幻觉与反伪共识**：逐字证据护栏隔离无原稿依据的 `span_unbound` 幻觉引用；同源/单模型一致意见如实标示「独立性未充分确认」；非多数投票裁决器（`majority_vote_used=False`）完整保留专家分歧；
   - **可量化的真实科研效率提升**：QASPER 12 页真实论文只读文档哈希缓存加速 **625x–803x**；增量影响图定向复核跳过 **37.5%** 未受影响规则的同时保持 **100%** 证据等价性；Playwright 实测阅读器 V3 在真实 50K 字符长论文上全文检索 P95 仅 **29.96 ms**、逐字锚点定位 P50 仅 **0.03 ms**。
3. **诚实的科研级验证体系**：独立新增 Benchmark V3（14 真实+对照工作流案例 + 12 对抗场景，零硬编码，Combined `F1=0.9655`），并主动在未修改引擎与真实开源论文上复现并披露 **12 项真实引擎薄弱点（`EA-01..EA-12`）**，拒绝以测试集满分冒充开放世界准确率。

### 维度二：Agent 技术与系统能力（30 分）

1. **长期运行数字主体（HyperAgent / AgentOS 落地）**：
   - **自主规划与 DAG 调度**：声明式 `ToolCapabilityRegistry`（16 工具）+ 动态专家路由器 + Kahn DAG 拓扑环检测与并行波次执行；未激活专家显式标注 `not_executed` 及跳过理由。
   - **SQLite WAL 故障恢复与幂等性**：支持任务暂停、中断后从 WAL 恢复并复用已完成波次步骤（12 幕容灾模式 4 实测复用 4 步、重复执行数 `0`；并发压测 8 线程 192 写事务 `database is locked = 0`）。
   - **可审计透明执行**：Round 3 全新上线 **Agent 轨迹浏览器** 与 **科研判断 10 要素可解释面板**（`hidden_chain_of_thought_fabricated=False`、`auditable_evidence_only=True`），拒绝编造隐藏思维链。
   - **生产级稳定性与安全加固**：6 线程持续并发压测 **2,560 次请求 0 错误**（70.6 req/s，RSS 净增仅 `+5.45 MB`），11 域安全对抗 **11/11 PASS**，审计现场主动发现并修补 3 项真实高/中危安全漏洞（`R3-SEC-01/02/03`），1,408 文件零凭据泄露。
   - **跨版本 26 套回归全绿**：`321 passed, 0 failed, 111 subtests passed`，零修改历史测试预期；Playwright 真实浏览器 **22/22 PASS**（5 视口 `0px` 溢出、零点击闪烁）。

### 维度三：openJiuwen 生态能力深度使用（20 分）

- **真实运行时深度耦合（非 PPT 概念贴牌）**：AST + 运行时双重取证确认 **17 个源文件** 真实调用 `openjiuwen.core` (`0.1.19.post2`) 的 **8 大子模块**（`core.workflow` 4 条主链路 DAG、`ReActAgentEvolve` + `ContextEngineConfig`、`AgentRail` 原生子类 `VerbatimEvidenceRail`、`LocalFunction/ToolCard`、`foundation.llm`、`LLMCallOperator` 受控自演进、`log_config` 隐私日志）。
- **多智能体蜂群与 MCP 双通道**：`WorkSwarm 0.2.7` 驱动隔离双轨并行盲审、一票否决与 `BudgetLedger` 熔断；`FastMCP 3.4.9` 与 Native stdio MCP 实现 **6/6 工具 100% 对等**。

### 维度四：openJiuwen 生态资产与开源贡献（20 分）

- **7 套全品类可复用 Agentic Hub 生态资产**（`release/V8-Round3/ecosystem_hub_packages/`）：完整覆盖 **Plugin / Skill (×2, 含 V8 新增第 7 资产 `scientific-quality-v2-skill`) / SwarmSkill / Connector / Expert / Expert Team** 六大官方品类，**7/7 洁净沙盒自检 PASS、0 密钥泄露**，全部如实标示 `Pending Manual Upload`（待团队人工登录上架，绝不伪造已上架状态）。
- **真实上游社区 Issue / PR 贡献**：向 `openJiuwen-ai/agent-core` 提交了源自真实集成痛点的 **Issue #3730 / PR #3731**（`DefaultLogger` 可配置 `stderr` 流防止污染 stdio MCP）与 **Issue #3728 / PR #3729**（Pydantic v2 `ConfigDict` 迁移），当前只读核查为 `open`，待作者本人完成 CLA 签署并推进合并。

---

## 二、现场评委 3 分钟高光体验路径

1. 打开 Web 工作台 → 进入 **「V8 工作台 V3」** → 顶部下拉一键载入 **真实 CC BY 4.0 论文 QASPER（12 页 / 50,144 字符）**，展示 PDF SHA-256 校验、结构化徽标、搜索上下跳与并排 Diff；
2. 切换 **「工单 V2 中心」**，点击 **「验证硬门禁：模拟模型越权关闭」**（实时展示 HTTP 403 拦截）与 **「查看 10 要素可解释判断面板」**；
3. 切换 **「Agent 轨迹与 12 幕演示」**，一键运行 **12 幕真实论文演示**（可切换「模型 402 降级」或「WAL 中断恢复」容灾模式），现场展示 21 项真实工具轨迹、625x–803x 只读缓存加速、零伪造 Token/费用与双 SHA-256 审计账本。
