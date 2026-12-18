# 《论衡 LunHeng》V8.0.0-rc.1 — openJiuwen 生态真实使用、原创边界与 FAQ Q40 合规报告

本报告以**真实代码路径、模块接口与实测回执**为依据，逐项厘清《论衡 LunHeng》对 openJiuwen 框架的深度使用、团队自主原创架构、可复用生态资产及 FAQ Q40 第三方代码合规核算，杜绝空洞口号。

---

## 1. openJiuwen 框架能力真实集成映射表

| openJiuwen 核心能力 | 锁定版本 | 论衡源码调用位置 | 真实工程作用与测试证据 |
|---|---|---|---|
| **Agent Core 工作流图编排** (`Workflow` / `WorkflowComponent` / `Start` / `End`) | `openjiuwen 0.1.19.post2` | `demo/prototype/jiuwen_adapter.py`、`demo/prototype/jiuwen_semantic.py`、`demo/prototype/jiuwen_counterevidence.py` | 驱动语义主张核查、反证检索与双轨审计编排（`test_jiuwen.py`、`test_counterevidence.py` PASS） |
| **`AgentRail` 继承与护栏扩展** (`openjiuwen.core.single_agent.rail.AgentRail`) | `openjiuwen 0.1.19.post2` | `demo/prototype/jiuwen_rails.py`、`demo/ecosystem/verbatim-evidence-rail-plugin/` | 实现 `VerbatimEvidenceRail`：强制逐字引文命中原文（拦截 `span_unbound` 幻觉）、工具白名单、调用预算封顶与敏感信息脱敏（`test_jiuwen_rails.py` PASS） |
| **`LocalFunction` 标准工具装配** (`openjiuwen.core.foundation.tool`) | `openjiuwen 0.1.19.post2` | `demo/prototype/jiuwen_investigator.py`、`demo/ecosystem/scientific-quality-v2-skill/`、`demo/ecosystem/scientific-reproducibility-expert/` | 将确定性科研复算、5 学科规则审计、8 维复现性检查封装为 `openjiuwen` 原生工具供 ReAct 调查员调用（`test_jiuwen_investigator.py` PASS） |
| **隐私日志配置与多厂商 `ProviderType` 适配** | `openjiuwen 0.1.19.post2` | `demo/prototype/privacy_logging.py`、`demo/prototype/model_resilience_v4.py` | 静默 SDK 控制台日志避免污染 stdio MCP/IPC，并将 6 供应商统一映射至 `ProviderType`（`test_v8_round4_model_resilience.py` 21/21 PASS） |
| **WorkSwarm / `SwarmFlow` 多智能体编排与 WAL 人工关口** | `workswarm 0.2.7` + `openjiuwen 0.1.19` | `demo/prototype/jiuwen_swarm.py`、`demo/prototype/swarm_worker.py`、`demo/prototype/swarm_agentic_worker.py`、`demo/prototype/swarmflow/lunheng_review_flow.py` | 隔离子进程运行 `openjiuwen.agent_teams.workflow.engine.runner.run_workflow`，执行 `map_parallel` / `phase` / `human` / `verify` 一票否决与 WAL 断点续跑（RC1 实测 `available: True`，`test_agentic_swarm_flow.py`、`test_swarmflow_review.py` PASS） |
| **FastMCP & Native stdio MCP 双协议服务** | `fastmcp 3.4.9` + `mcp 1.30.0` | `demo/prototype/mcp_service.py`、`demo/prototype/cli.py` | 暴露 6 个确定性科研核查工具（`lunheng_check_data_integrity` / `statistics` / `claim_scope` / `references` / `numeric_consistency` / `compute_facts`），CLI / FastMCP / Native MCP 100% 逐字对等（`test_v5_cli_mcp_parity.py`、`test_mcp_service.py` PASS） |

---

## 2. 长期科研任务中心与 openJiuwen HyperAgent / AgentOS 理念的落地对应

openJiuwen 社区提出将 Agent 从“问一句答一句”的问答助手升级为“**能长期接收任务、跟进执行、断点恢复并沉淀经验的数字主体**”。《论衡》在 `demo/prototype/long_task_center_v4.py` 中将其落地为可审计的科研生产实现：

1. **9 态 SQLite WAL 持久任务状态机**：`pending → planning → running → awaiting_human / paused / recoverable → completed / failed / cancelled`，经真机 OS 强杀进程（PID `50912 → 77140`）实测 `PRAGMA integrity_check=ok`、已完成步骤复用且 `duplicate_executions=0`。
2. **状态驱动主动跟进**：聚合未确认作者工单、待审长任务、修订后未复核与中断可恢复任务，零虚假后台轮询、零未经授权外发。
3. **项目隔离的受治理经验沉淀**：经验演进须先入候选区→通过 A/B 回归门禁→由人类作者显式签核（模型越权审批/回滚均被 HTTP 403 拦截），并支持作者一键审计回滚。

---

## 3. 团队自主原创的核心能力

除上述框架集成外，《论衡》全部科研领域核心逻辑均为团队 100% 自主研发：
- **确定性科研证据内核**（`engine.py`、`computed_facts.py`、`numeric_evidence.py`、`claim_ledger.py`、`latex_project.py`、`pdf_text.py`）
- **多模态科研图表 V2 与跨论文证据网络 V2**（`multimodal_figure_v2.py`、`cross_paper_network_v2.py`、`open_research_adapter.py`）
- **深层科研质量引擎 V2 与五大学科版本化规则包**（`scientific_quality_v2.py`、`quality_rules/`、`deep_quality_engine.py`）
- **动态专家路由与五阶段独立反证协作 V2**（`expert_collaboration_v2.py`）
- **阅读器 V3、11 态工单 V2、Agent 轨迹浏览器、长期任务中心与现代冷调中性色原生 Web UI**（`v8_workspace_v3.js`、`v8_workspace_v3.css`、`ticket_workflow_v2.py`、`long_task_center_v4.py`、`model_resilience_v4.py`）
- **48 例 Benchmark V4 评测集与反作弊审计工具链**（`v8_benchmark_v4.py`、`audit_v8_round4_1_benchmark_integrity.py`）

---

## 4. FAQ Q40（第三方开源有效代码占比 ≤ 30%）实测核算与披露

依据官方赛事群 FAQ Q40 最新口径（针对**作品有效代码量**考察原创性，核心架构/Agent 编排/工作流/核心业务逻辑须团队自主完成，第三方通用依赖须披露来源、版本、开源协议及用途），我们对当前 `release/v8.0.0-rc1` 代码树执行了实时统计（不计测试文件、不将任何第三方 pip 包代码计入团队原创）：

| 代码/依赖类别 | 文件数 | 代码行数（LOC） | 来源与许可证 | 说明 |
|---|---:|---:|---|---|
| **团队原创核心原型** (`demo/prototype/**/*.py`，不含 `tests/`) | `122` | `116,282` | 团队自主研发（Apache-2.0） | 核心引擎、证据核查、规则包、多专家协作、长任务中心、API/CLI/MCP |
| **团队原创原生前端 UI** (`demo/prototype/web/*.{html,js,css}`) | `61` | `48,499` | 团队自主研发（Apache-2.0） | **零第三方前端重框架**（无打包 React/Vue/Three.js 等第三方 JS 库，`third_party_vendored_js_libs = 0`） |
| **团队原创构建/验收/原生启动器** (`demo/tools/**/*.{py,c,nsi}`) | `118` | `33,122` | 团队自主研发（Apache-2.0） | 含 MinGW-w64 C11 原生启动器 `launcher.c` 与 NSIS 打包脚本 |
| **仓库内逐字复制的第三方业务代码** | `0` | **`0`** | — | **有效业务源码中第三方复制占比为 `0%`（远低于 ≤ 30% 红线）** |
| **通过依赖清单安装的第三方运行库** | `163` 个 pip 分发包 | *（不计入原创）* | 详见 `demo/THIRD_PARTY.md` 与 `v8-round4-release-manifest.json` | 含 `openjiuwen 0.1.19.post2` (Apache-2.0)、`workswarm 0.2.7` (Apache-2.0)、`pypdf 6.21.1` (BSD-3-Clause)、`fastmcp 3.4.9` (Apache-2.0)、`mcp 1.30.0` (MIT)、`httpx 0.28.1` (BSD-3-Clause)、`pydantic 2.14.1` (MIT) 等 |

> 完整第三方依赖来源、精确版本号、许可证及具体用途清单详见 [`demo/THIRD_PARTY.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/demo/THIRD_PARTY.md) 与 [`Competition-Package/16_THIRD_PARTY_AND_LICENSES.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/RC1/Competition-Package/16_THIRD_PARTY_AND_LICENSES.md)。

---

## 5. 可独立复用生态资产与上游贡献诚实汇总

- **7 套 Agentic Hub 生态资产**（覆盖 Plugin / Skill×2 / SwarmSkill / Connector / Expert / Expert Team 全 6 类）：本地洁净沙箱 **7/7 PASS**，当前状态 **`Pending Manual Upload`**（待本人登录上传）。
- **已提交上游 PR `#3731`**（`agent-core` 日志 `console_stream` 支持 `stderr`）：`OPEN`，**CLA 已签**，今日实时法医分析证实其唯一 CI 失败是上游无关的 `1/32,051` 偶发用例。
- **已提交上游 PR `#3729`**：`OPEN`、`conflicted`，已被上游已合入 `#3753` 替代，建议本人手动关闭、切勿重复提交。
- **新增通用上游候选补丁 `ToolBudgetAuditRail`**：本地 4/4 pytest PASS，零业务耦合，状态 **`LOCAL_DRAFT_AWAITING_USER_REVIEW`**（未擅自推送）。
