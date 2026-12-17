# 《论衡 LunHeng》V8.0 Round 3 — 系统架构与 Agent 工程设计报告

- **文档版本**：V8.0 Round 3（Competition Excellence）
- **研发分支**：`feature/v8-round3-competition-excellence`（独立工作树 `v8-round3-worktree`）
- **继承基线**：V7.0.0 (`v7.0.0`, `76a39cdc6a256dafab8b361a3153d16f57945e76`) → V8 Round 1 (`73fc8bddee7108b3b5946b945ebf244dfc985224`) → V8 Round 2 (`a1463bb4b36d3b6c181dc624bcb4b6418df26fed`)
- **不可变声明**：V7.0.0 源码、标签、发行物、数据库与正式提交包 `DEMO-不爱吃冻梨队-论衡.zip` 100% 保持原样未修改。

---

## 一、核心定位：从“一问一答助手”走向 openJiuwen HyperAgent / AgentOS 范式的科研数字主体

传统科研大模型工具大多停留在“上传片段 → 你问一句、它答一句 → 对话结束上下文丢失”的**一次性答题阶段**。这种形态在真实科研场景下存在四个致命短板：没有跨版本任务状态、无法强制执行证据护栏、无法留存可审计的修订闭环、也无法在项目生命周期内沉淀可复用的审查经验。

《论衡 LunHeng》V8.0 Round 3 与 openJiuwen 社区倡导的 **HyperAgent / AgentOS** 理念高度同频——将科研智能体打造为**长期运行、任务驱动、持续成长、边界可控的科研数字主体**：

| openJiuwen HyperAgent / AgentOS 核心维度 | 传统对话式 AI 助手 | 《论衡 LunHeng》V8 Round 3 工程落地 |
|---|---|---|
| **接收复杂科研任务** | 单轮 Prompt 问答，无任务结构 | 声明式 `ToolCapabilityRegistry`（16 工具）+ Kahn DAG 无环编排 + 动态专家路由（7 类专家按学科与风险按需激活，未调用显式标注 `not_executed`） |
| **长期跟进执行与容灾** | 断线/报错即丢失进度 | SQLite WAL 持久化运行账本（`v8_expert_runs.sqlite3`、`v8_workspace_v2.sqlite3`、`v8_demo_runs.sqlite3`）+ 步骤级暂停/断点续跑/幂等重放 + 11 态工单 V2 生命周期 |
| **边界护栏与独立反证** | 顺从用户/盲目迎合/编造引用 | openJiuwen 原生 `AgentRail`（`VerbatimEvidenceRail` 逐字证据护栏）+ 五阶段独立反方审查 + 非多数决冲突裁决（`majority_vote_used=False`）+ 模型永不可关闭工单（HTTP 403） |
| **持续沉淀与受控演进** | 经验随窗口清空或不受控自改 | 项目级严格隔离 `ResearchDecisionMemoryStore`（`external_training_allowed=False`、`cross_project_sharing_allowed=False`）+ 候选规则隔离区（须经回归测试 + 作者人工审签方可生效） |
| **可审计透明运行** | 黑盒输出或伪造思维链 | Round 3 新增 **Agent 轨迹浏览器** + **科研判断 10 要素可解释面板**（`hidden_chain_of_thought_fabricated=False`、`auditable_evidence_only=True`）+ SHA-256 防篡改审计链 |

---

## 二、总体分层架构

```mermaid
flowchart TB
    subgraph UI["表现与交互层 (Web 工作台 V3 · CLI · MCP · 桌面 WebView2)"]
        R3["阅读器 V3 (双栏宽比 / 长文检索上下跳 / 划词建单 / 并排 Diff)"]
        T2["工单 V2 中心 (11 态严格 FSM / 8 问题一屏速览 / 10 要素判断面板)"]
        EX["动态专家与五阶段独立反证工作区"]
        QD["科研质量驾驶舱 V2 (5 学科规则 / 10 维评估 / 投稿就绪智能)"]
        TR["Round 3 Agent 轨迹浏览器 × 效率审计 × 12 幕真实论文演示"]
        CMD["增强型全局命令面板 (Ctrl+K / Ctrl+Shift+F)"]
    end

    subgraph API["统一接口与安全治理层 (server.py · v8_api_bridge.py · cli.py)"]
        HTTP["Local Loopback HTTP API (Host/Origin 校验 · R3-SEC-01/02/03 路径与方法加固)"]
        MCP["FastMCP 3.4.9 / Native stdio MCP 双通道 (6/6 工具对等)"]
        CLI["统一 CLI (含 v8-benchmark-v3 / v8-trace-explorer / v8-demo-12act)"]
    end

    subgraph AGENT["openJiuwen 智能体编排与可观测核心"]
        CORE["openjiuwen.core 0.1.19.post2 (Workflow / ReActAgentEvolve / ContextEngine / LocalFunction / LLMCallOperator)"]
        RAIL["VerbatimEvidenceRail (继承 openjiuwen.core.single_agent.rail.AgentRail)"]
        SWARM["WorkSwarm 0.2.7 (SwarmFlow / BudgetLedger / 盲审 / 一票否决 / human WAL)"]
        DAG["动态专家路由器 V2 + Kahn DAG 环检测 + 五阶段独立反证 + 非多数决裁决"]
        OBS["Round 3 AgentTraceExplorer + 10 要素判断面板 + ReadOnlyDocumentHashCache + DemoRunRecorder"]
    end

    subgraph ENGINES["确定性科研核查与多模态数据引擎 (100% 离线可复现基座)"]
        SQ["深度科研质量引擎 V2 (5 大学科规则包 / 11 项研究设计 / A-B-C 统计 / 6 级主张强度)"]
        MM["多模态科研图表引擎 V2 (11 类图表 / 5 级数值溯源 / 便携纯 stdlib 模式 / SVG 安全扫描)"]
        CP["跨论文科研证据网络 V2 (8 层实体图 / 6 类非朴素冲突归因 / 7 信号独立性审计)"]
        OR["开放科研数据适配层 (SSRF 白名单 / 5 级访问权限 / 不绕过付费墙)"]
        IMP["科学修订影响图 + 最小必要定向增量复核"]
    end

    subgraph STORE["持久化与项目严格隔离存储层 (SQLite WAL + SHA-256 链)"]
        DB1["v8_workspace_v2.sqlite3 (工单 V2 / 审计链 / 项目决策记忆)"]
        DB2["v8_expert_runs.sqlite3 (专家 WAL 运行轨迹 / 断点恢复 / 幂等键)"]
        DB3["v8_quality_rules.sqlite3 (版本化规则包 / 候选规则隔离区)"]
        DB4["v8_demo_runs.sqlite3 (Round 3 12 幕演示 SHA-256 WAL 账本)"]
        DB5["projects.sqlite3 / sessions.sqlite3 / open_research_cache.sqlite3"]
    end

    UI --> API
    API --> AGENT
    AGENT --> ENGINES
    AGENT --> STORE
    ENGINES --> STORE
```

---

## 三、V8 Round 3 核心新增工程组件

1. **真实科研工作流基准与主动误差分析引擎（`demo/prototype/v8_benchmark_v3.py`）**
   - 串联 14 个完整科研工作流阶段与 12 个对抗性场景，100% 零 `case_id` 硬编码（通过动态 ID 随机化与内容变异翻转测试验证）。
   - 计算全部 11 项指标，严格按 `overall`、`by_source_type`、`by_discipline`、`adversarial_12`、`combined_all` 分层，分母为 0 强制输出 `null`。
   - 内置 `run_error_analysis_v3`，实时探测未修改的真实 V8 引擎，在合法开源论文与典型边缘样本上主动暴露 12 项真实短板（`EA-01..EA-12`）。

2. **Agent 轨迹浏览器、10 要素判断面板与 12 幕真实演示后端（`demo/prototype/agent_trace_observability_v3.py`）**
   - `build_agent_trace_explorer`：从真实运行轨迹与 SQLite WAL 聚合任务目标、步骤拆解、Kahn DAG 节点/边/并行波次、选中与 `not_executed` 专家理由、工具调用、五阶段反证、非多数决裁决、故障重试与诚实模型遥测。
   - `build_scientific_judgment_panel_v3`：强制包含 10 个科研判断要素，硬约束 `hidden_chain_of_thought_fabricated=False`、`auditable_evidence_only=True`，并对照原文逐字验证引文片段。
   - `ReadOnlyDocumentHashCache` & `audit_agent_runtime_efficiency`：基于文档 SHA-256 的线程安全只读深拷贝缓存，明确禁止缓存可变工单状态、禁止绕过独立反证；在真实 QASPER 12 页论文上实测缓存加速 **625x–803x**，且增量定向复核跳过 **37.5%** 未受影响规则的同时保持 **100%** 证据等价性。
   - `DemoRunRecorder` & `run_12act_real_paper_demo`：基于合法 CC BY 4.0 论文 QASPER（`2021.naacl-main.365.pdf`）运行 12 幕真实端到端演示，支持标准离线、断网/超时容灾、模型 HTTP 402 余额不足降级与 SQLite WAL 中断恢复 4 种模式，每轮写入 SHA-256 哈希链 WAL 账本。

3. **稳定性、性能、安全与洁净部署验证工具链**
   - `demo/tools/run_v8_round3_stability_perf_sec.py`：全栈 10 操作 P50/P95/Max 实测 + 7 场景并发长稳压测 + 11 域安全对抗验证。
   - `demo/tools/verify_v8_round3_clean_deploy.py`：中文+空格隔离路径 12 步洁净部署验证 + 只读 Windows 便携嵌入式 CPython 运行时兼容验收（5/5 PASS）。
   - `demo/tools/audit_v8_round3_ecosystem.py`：openJiuwen 17 文件 AST+运行时取证、6+1 共 7 套 Agentic Hub ZIP 洁净沙盒自检、只读上游 PR/仓库状态核查。
   - `demo/tools/verify_v8_round3_e2e.py`：真实 Chromium Playwright 全链路 22 项验收 + 5 套响应式视口零溢出校验。

---

## 四、认识论安全与架构不变量（Hard Invariants）

所有 V8 Round 3 API、CLI、Web UI 与测试套件共同强制执行以下 9 条系统级不变量：

1. **零伪造模型与费用遥测**：离线或模型调用失败（含 HTTP 402）时，恒有 `model_succeeded=False`、`actual_tokens=null`、`actual_cost_usd=null`。
2. **零隐藏思维链伪造**：所有 10 要素判断面板恒有 `hidden_chain_of_thought_fabricated=False`、`auditable_evidence_only=True`。
3. **未调用专家显式标注**：所有未被路由执行的专家均标注 `not_executed` 及原因，绝不伪装已运行。
4. **反伪独立性**：同源/单模型/离线多专家一致意见恒标记「独立性未充分确认」，绝不以人多势众替代独立证据。
5. **非多数决冲突裁决**：`majority_vote_used=False`，强制保留未决分歧供作者裁决。
6. **作者专属终态权**：`model` / `agent` / `system` 尝试关闭工单或审批候选规则一律返回 HTTP `403`。
7. **口头回复不可闭环**：未对正文做实质性修订时，需证据核验的工单强制保持 `Unresolved`。
8. **严禁预测录用概率**：投稿就绪评估恒有 `predicts_acceptance=False`、`acceptance_probability=null`。
9. **严格项目与目录隔离**：程序目录与用户数据目录分离；跨项目工单、记忆、批注访问一律返回 `404`/`403`；严禁跨项目共享或外部模型训练。
