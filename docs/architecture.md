# 论衡（LunHeng）系统架构设计（Flagship V5）

## 1. 架构设计目标

科研论文投稿前自查面临一对固有矛盾：**纯规则脚本无法理解自然语言语境限定**（例如 CASIMIR 论文同一句中以 `large test` 与 `small test` 区分两个测试子集），而**纯大模型审稿存在引文幻觉、数值算错、多数决抹平反证以及越权拍板风险**；同时，真实作者还需要从单次校对跨越到多项目版本管理、12 维投稿就绪检查、修改影响面追踪与可中断恢复的自主科研任务编排。

论衡 Flagship V5 设计并实现了**双轨可信科研智能体平台架构（Dual-Track Trustworthy Research Agent Architecture）**：
- **轨道 A（确定性事实内核与科研结构分析）**：按可复算规则校验数据划分、混淆矩阵、正文/表格数值区间、文献元信息与来源文件 SHA-256 哈希，构建权威工单基线、12 维投稿就绪核验与科研一致性影响网络；
- **轨道 B（openJiuwen 自主推理、任务规划 DAG 与双轨协同蜂群）**：以原生 `ReActAgentEvolve`、`VerbatimEvidenceRail`、`WorkSwarm SwarmFlow`、`LLMCallOperator` 及 V5 自主科研任务规划器承担多工具调查、可暂停/0 重复恢复 DAG 执行、4 角色盲审、逐字补丁生成与 A/B 门禁护航自演进，**模型意见仅作证据化候选参考，绝不自动关闭确定性工单**。

## 2. 总体系统架构与分层说明

```text
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  多端现代极简交互层（Flagship Studio V5 Web · 原生桌面内置 WebView2 · CLI · FastMCP） │
│  [V5 现代中性色/WCAG AA] [阅读器 Pro(大纲TOC/实时检索/逐字复制)] [Ctrl+K 自然语言路由]│
│  [多项目空间 & 12维就绪] [任务规划DAG恢复中心] [科研一致性影响地图] [沙盒试修/回复信] │
│  [论衡.exe 内置 webview2_host.dll：Ctrl+Shift+S / F6 0ms 保态切换 + V5 双主题同步]    │
└────────────────────────────────────┬─────────────────────────────────────────────────┘
                                     │ Loopback HTTP / Desktop IPC / CLI / FastMCP (stdio)
┌────────────────────────────────────▼─────────────────────────────────────────────────┐
│  材料导入、多项目空间与来源映射层（ingest / latex_project / projects_store / facts）  │
│  Word · 单/多文件 LaTeX ZIP（安全内存展开）· Markdown · 文字 PDF · 逐行实验 CSV        │
│  → 统一 Document 快照 + 文件 SHA-256 + 源码起止行号/单元格坐标 + 只读事实表 + 项目库  │
└───────────────────┬─────────────────────────────────────────┬────────────────────────┘
                    │ 轨道 A：确定性权威基线与结构网络         │ 轨道 B：openJiuwen 智能体引擎
┌───────────────────▼────────────────────┐   ┌────────────────▼────────────────────────┐
│ openJiuwen Core Workflow 并行图        │   │ openJiuwen ReActAgentEvolve             │
│ (Workflow / WorkflowComponent)         │   │ + 7 个原生 LocalFunction（含引文连接器） │
│ · 5 类确定性规则专家                   │   │ + VerbatimEvidenceRail 逐字证据护栏     │
│ · submission_readiness 12 维投稿就绪   │   │ + ContextEngineConfig 上下文窗口治理    │
│ · consistency_network 影响传播与矩阵   │   │ + LLMCallOperator + 4项 A/B 回归门禁    │
│ · patch_workbench 内存沙盒试修复算     │   │ + task_planner 8工具动态 DAG & WAL 恢复 │
└───────────────────┬────────────────────┘   └────────────────┬────────────────────────┘
                    └────────────────────┬────────────────────┘
                                         ▼
┌──────────────────────────────────────────────────────────────────────────────────────┐
│  WorkSwarm 双轨协同蜂群（隔离环境 .workswarm-venv · SwarmFlow Engine）                 │
│  Phase 1 map_parallel(5规则) → Phase 2 parallel+agent(4角色盲审, 异构多厂商路由)       │
│  → Phase 3 逐字证据闸门(隔离 span_unbound) → Phase 4 verify(一票否决反事实矩阵)        │
│  → Phase 5 human() WAL 暂停/0重复恢复 + BudgetLedger 令牌熔断 → Phase 6 定向复核       │
└────────────────────────────────────┬─────────────────────────────────────────────────┘
                                     │
┌────────────────────────────────────▼─────────────────────────────────────────────────┐
│  本地安全、多协议模型桥与持久化层（零密钥入仓）                                        │
│  · openjiuwen.core.foundation.llm（OpenAI 兼容 / Anthropic：ModelArts/DeepSeek 等）   │
│  · academic-citation-connector（Crossref DOI / arXiv Atom 只读抗 SSRF 元信息核验）     │
│  · Windows DPAPI 密钥保险箱（%LOCALAPPDATA%\LunHeng\api.key）                          │
│  · SQLite WAL（项目空间 + 会话历史 + 任务规划检查点 + 经验库/演进提案）· SHA-256 审计链 │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

## 3. 多格式安全源稿解析与原生桌面内置工作室架构

### 3.1 多文件源稿解析与安全防线
- `latex_project.py` 与 `latex_import.py` 仅在纯内存中静态解析 `.zip` 中的 `\input`、`\include`、`\subfile` 引用图，**绝不调用 TeX 编译器或执行任意宏命令**。
- 展开后的正文与表格精确保留 `source_path`、文件 SHA-256、起止行号及 `source_cells` 网格坐标。
- 对路径穿越、符号链接、加密压缩包、循环引用、缺失子文件、异常压缩比及超限体积实施原子拒绝，失败导入不破坏当前会话。

### 3.2 原生桌面内置 WebView2 研究工作室（`webview2_host.dll`）与 V5 设计系统统一
- 传统 Tkinter 桌面端依赖外部浏览器跳转导致上下文割裂；而直接用 Python `ctypes` 编写 WebView2 COM 回调会因 Edge IPC 线程触发 CPython GIL 崩溃。
- 论衡采用自研 **125 KB 零外部依赖 C++17 原生 COM 宿主**（`demo/prototype/native/webview2_host.cpp` → `webview2_host.dll`），在 C++ 层处理异步回调与无锁状态字，由 Python 主线程（`desktop_webview2.py` + `desktop_web.py`）安全轮询与尺寸同步：
  - 将「研究工作室」升级为桌面一级内置视图（`Ctrl+Shift+S` / `F6` / 命令面板随时切换），后台保活实现 **0ms 零重载切换**；
  - V5 同步重构原生桌面调色板（`desktop_widgets.py`）与 Web 样式系统（`v5_modern.css`），两者共用现代冷灰中性色基准（Light `#f7f8fa`/`#ffffff`/`#0f172a`、Dark `#090d12`/`#10151c`/`#f1f5f9`），明暗切换双向联动且打开原生弹窗时自动治理 HWND Z-order。

## 4. 双轨 Agent 编排、自主任务规划与科研一致性网络

### 4.1 自主证据调查员（`prototype/jiuwen_investigator.py`）与 `VerbatimEvidenceRail`
- 基于 `ReActAgentEvolve`、`ReActAgentConfig` 与 `ContextEngineConfig` 注册 **7 个原生 `LocalFunction`**：`inspect_manuscript_span`、`compute_verified_facts`、`run_deterministic_check`、`search_counterevidence`、`query_audit_experience`、`propose_verbatim_patch` 及直接接入自 `academic-citation-connector` 的第 7 工具 `verify_citation_metadata`。
- `prototype/jiuwen_rails.py` 继承原生 `openjiuwen.core.single_agent.rail.AgentRail`：入口强制工具白名单与调用步数熔断（`max_tool_calls=8`），出口脱敏潜在凭据、逐字绑定全部候选引文（未匹配项隔离至 `rejected_citations` 并标记 `span_unbound`）并拦截越权结案措辞。

### 4.2 V5 自主科研任务规划智能体与 WAL 恢复中心（`prototype/task_planner.py`）
- `ResearchTaskStore` 基于 SQLite WAL（`agent_tasks.sqlite3`）维护任务生命周期、有序依赖步骤与单步执行产物；
- 规划器依据用户自然语言目标与当前稿件特征动态生成最小必要 DAG（按需编排 8 类真实核查与分析工具，而非固定脚本），每完成一步立即持久化检查点；支持显式 `pause_after_step` 暂停与异常中断后 **0 重复计算续跑**、失败重试、任务取消、Markdown 任务报告导出，并通过 `route_natural_command()` 赋能 `Ctrl+K` 全局命令面板的自然语言导航与执行。

### 4.3 V5 科研一致性网络与修订影响传播地图（`prototype/consistency_network.py`）
- 从标准化稿件快照自动识别规范论文结构章节（摘要/引言/方法/实验/结果/讨论/结论/参考文献/附录），执行图表编号交叉引用审计（精确检出悬空引用与未引用图表）；
- 构建可追溯的 **规则工单 → 表格/关键主张 → 论文结构章节** 影响传播图（仅使用真实工单锚点、同段归属、表格引用与同指标账本 4 类确定性边，**零虚构连线**），配合主张—证据—反证矩阵（显式标记 `deterministic_fact` / `heuristic_extraction`）与 8 维方法可复现性清单，实现“一处修订牵连半径可视化”与原稿/沙盒双向跳转。

### 4.4 WorkSwarm 双轨协同蜂群（`prototype/swarmflow/lunheng_agentic_swarm_flow.py`）
- 运行在隔离解释器 `.workswarm-venv`（`workswarm 0.2.7` + `openjiuwen 0.1.19`），经 JSON IPC 子进程隔离依赖与凭据：
  1. `map_parallel` 并行执行 5 类确定性规则基线；
  2. `parallel` + `agent(schema=BLIND_SCHEMA)` 并行调度 4 位语义专家盲审（支持 4 厂商异构角色路由配置）；
  3. 逐字证据闸门拦截 `span_unbound` 幻觉候选项；
  4. `verify(Reviewer(kind='verdict'))` 跨角色一票否决质询（保留分歧并输出多数决 vs 一票否决反事实对照卡与 4×N 热力矩阵）；
  5. `human(label='author_revision')` 触发真实 WAL 暂停与 **0 次重复模型调用恢复**，配合 `BudgetLedger` 令牌熔断及定向复核。

## 5. 多项目工作空间、12 维投稿就绪与人机共治自演进

- **多项目工作空间（`prototype/projects_store.py`）**：SQLite WAL（`projects.sqlite3`）管理多科研项目、置顶/归档、关联历史复审会话及自定义投稿清单，杜绝虚假预设演示项目污染。
- **12 维投稿前就绪中心（`prototype/submission_readiness.py`）**：基于真实规则覆盖、正文结构声明检测与复审工单状态评估 12 项投稿要素（目标结论、样本量、表文一致性、统计复算、图表编号、参考文献、复现细节、数据/代码、伦理/IRB、利益冲突、作者贡献、待办闭环），逐项回溯原文证据且**绝不虚构综合评分**；同步开放 CLI `readiness` 子命令。
- **经验记忆与 A/B 回归门禁自演进（`audit_experience.py` + `evolution_arena.py`）**：SQLite WAL 沉淀误报限定词与核查口径并生成 Diff 提案；批准前强制通过 4 项离线 A/B 回归门禁并签发 SHA-256 回执，经作者显式审签后由 `LLMCallOperator.set_parameter("system_prompt", ...)` 注入后续调查，支持随时回滚。

## 6. 核心接口设计

| 接口层 | 端点 / 方法 | 核心职责 |
| --- | --- | --- |
| **源稿与核查 REST** | `GET /api/fixtures`、`POST /api/load-fixture`、`POST /api/import`、`POST /api/review`、`POST /api/recheck-changes` | 实稿一键载入、多格式安全导入、确定性双轨预审与修订定向复核 |
| **V5 项目与 12 维就绪 REST** | `GET/POST /api/projects`、`POST /api/projects/update`、`/link`、`/unlink`、`/checklist`、`POST /api/submission-readiness` | SQLite WAL 多项目工作区 CRUD、会话绑定、自定义核对清单与 12 维确定性投稿就绪评估 |
| **V5 自主规划 DAG 与指令 REST** | `GET /api/agent/tasks`、`POST /api/agent/plan`、`/plan-execute`、`/tasks/resume`、`/tasks/cancel`、`POST /api/agent/command-route` | 动态 8 工具任务规划 DAG、逐步 WAL 检查点执行/暂停/0 重复恢复/取消、Markdown 导出与 `Ctrl+K` 自然语言路由 |
| **V5 科研一致性网络 REST** | `POST /api/consistency-network` | 论文规范章节拆解、图表交叉引用审计、主张—证据—反证矩阵、可追溯影响传播地图与 8 维可复现性清单 |
| **自主调查与双轨蜂群 REST** | `POST /api/agent/investigate`、`POST /api/agentic-workflow/start`、`respond`、`GET /api/agentic-workflows` | `ReActAgentEvolve` + `VerbatimEvidenceRail` 深度调查；WorkSwarm 双轨蜂群与 WAL 人工关口恢复 |
| **记忆、门禁、试修、对比、回复信** | `GET/POST /api/experience`、`POST /api/experience/evolve\|decision`、`POST /api/evolution/ab-evaluate`、`POST /api/sandbox-patch-recheck`、`POST /api/swarm-debate-matrix`、`POST /api/sessions/compare`、`POST /api/rebuttal-draft` | 经验库与 `LLMCallOperator` 自演进、4 项 A/B 门禁、内存沙盒试修 `.patch`、反事实辩论矩阵、跨版本 SHA-256 对比与逐点审稿回复信 |
| **生态、护栏沙盒与回放 REST** | `GET /api/ecosystem-telemetry`、`GET /api/benchmark-telemetry`、`POST /api/rail-sandbox`、`POST /api/connector-sandbox`、`GET /api/health` | 7 项 SDK + 6 类全满贯 Hub 资产遥测、12 步实测轨迹回放、零密钥 `AgentRail` 攻防与抗 SSRF 连接器沙盒 |
| **桌面原生嵌入桥** | `webview2_host.dll`（`wv2_create/navigate/resize/eval_js/set_visible/destroy`）+ `window.lunhengEmbedded` | 零 GIL 冲突原生 WebView2 嵌入、视图直跳、桌面稿件热加载与 V5 双主题同步 |
| **CLI 与标准 MCP 工具服务** | `prototype/cli.py`（含 `readiness` / `report` / `review`）与 `prototype/mcp_server.py`（FastMCP stdio） | 向终端流水线与外部 IDE/Agent 暴露确定性核查、投稿就绪评估与只读事实复算工具 |

## 7. 项目核心目录结构

```text
LunHeng/
└── demo/
    ├── prototype/
    │   ├── server.py                 # Loopback HTTP API（全链路 + V5 12 组新路由）与安全隔离
    │   ├── projects_store.py         # V5 SQLite WAL 多项目科研空间与自定义核对清单
    │   ├── submission_readiness.py   # V5 12 维确定性投稿前就绪核验引擎
    │   ├── task_planner.py           # V5 自主科研任务规划 8 工具 DAG、WAL 恢复与 NL 命令路由
    │   ├── consistency_network.py    # V5 科研一致性网络、主张矩阵、图表体检与影响传播地图
    │   ├── jiuwen_adapter.py         # openJiuwen Core Workflow 5 规则并行图编排
    │   ├── jiuwen_investigator.py    # ReActAgentEvolve + 7 LocalFunction + ContextEngineConfig
    │   ├── jiuwen_rails.py           # 继承原生 AgentRail 的 VerbatimEvidenceRail 护栏
    │   ├── audit_experience.py       # SQLite WAL 经验记忆库 + LLMCallOperator 自演进
    │   ├── llm_bridge.py             # openjiuwen.core.foundation.llm 多协议安全模型桥
    │   ├── rebuttal_composer.py      # 逐点审稿回复信确定性编排（中/英/LaTeX + [E#] 锚点 + Diff）
    │   ├── patch_workbench.py        # 内存沙盒试修、确定性即时复算、回归检测与统一 .patch 生成
    │   ├── debate_matrix.py          # 多数决 vs 一票否决反事实矩阵、4×N 投票分析与异构角色路由校验
    │   ├── evolution_arena.py        # 4 项确定性自演进 A/B 回归门禁（含 SHA-256 门禁回执）
    │   ├── version_compare.py        # 跨会话/跨版本冲突收敛对比与源文件 SHA-256 变更审计单
    │   ├── connector_probe.py        # academic-citation-connector 核心桥接、第 7 工具与抗 SSRF 沙盒
    │   ├── benchmark_panel.py        # 8 篇语料/30 分钟长稳/12 步实测轨迹回放只读遥测聚合
    │   ├── ecosystem_telemetry.py    # 7 项 SDK / 6 类全满贯 Hub 资产遥测 + 零密钥护栏沙盒引擎
    │   ├── cli.py / mcp_server.py    # 离线 CLI（含 readiness 子命令）与 FastMCP stdio 工具服务
    │   ├── swarmflow/                # WorkSwarm SwarmFlow 双轨协同蜂群工作流定义
    │   ├── native/webview2_host.cpp  # 125KB 零依赖 C++17 Edge WebView2 原生 COM 宿主
    │   ├── desktop_*.py              # Windows 原生工作台（V5 现代冷色调）与内置 WebView2 研究工作室
    │   ├── web/                      # Flagship Studio V5（v5_modern.css + 4 大 V5 模块 + v4 全链路前端）
    │   └── tests/                    # 后端、V5、桌面、CLI/MCP、生态与设计系统自动化回归套件
    ├── ecosystem/                    # 6 类全满贯零 UI Agentic Hub 可复用资产（含 SKILL.md 与自检脚本）
    ├── evidence/                     # 开放论文评测、历史联网实测、30 分钟长稳、6/6 洁净环境审计回执
    ├── tools/                        # 1080P 录屏、22 页 PPTX 构建、洁净环境审计、多视口 Playwright 与提交包校验器
    ├── docker-compose.yml / Dockerfile
    └── setup.ps1 / start.ps1
```

## 8. openJiuwen 框架使用位置总览

| openJiuwen 组件 | 源码接入位置 | 核心链路职责 |
| --- | --- | --- |
| `openjiuwen.core.foundation.llm` | `demo/prototype/llm_bridge.py` | 统一多协议模型客户端（OpenAI 兼容 / Anthropic）与超时/安全约束 |
| `openjiuwen.core.single_agent.ReActAgentEvolve` + `LocalFunction` | `demo/prototype/jiuwen_investigator.py`、`connector_probe.py` | 7 工具多步自主调查、引文元信息核验、反证检索与逐字补丁生成 |
| `openjiuwen.core.single_agent.rail.AgentRail` | `demo/prototype/jiuwen_rails.py`、`ecosystem_telemetry.py` | 全生命周期工具白名单、步数熔断、脱敏、逐字引文审计与越权告警 |
| `openjiuwen.core.context_engine.ContextEngineConfig` | `demo/prototype/jiuwen_investigator.py` | 24 消息滑动预算治理与实时上下文占用追踪 |
| `openjiuwen.core.operator.LLMCallOperator` | `demo/prototype/audit_experience.py` | 作者审签驱动的 `system_prompt` 参数热更新与一键回滚 |
| `openjiuwen.core.workflow.Workflow` / `WorkflowComponent` | `demo/prototype/jiuwen_adapter.py` | 5 类确定性规则专家并行执行图与状态归并 |
| `openjiuwen.agent_teams.workflow.engine.swarmflow`（WorkSwarm） | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py` | 双轨蜂群 `map_parallel` + `parallel/agent` + `verify` + `human` WAL + `BudgetLedger` |

## 9. 边界与安全约束

- 仅绑定本机回环地址（Docker 容器内通过 Compose 仅映射宿主机 `127.0.0.1:8770`）；外部端点强制校验协议与域名，密钥仅存于 Windows DPAPI 或本地环境变量，绝不入仓。
- 不支持扫描 PDF OCR、深度统计模型重训、自动综合评分或科学创新性裁决；所有结构启发式提取与确定性规则事实严格分层标注；SHA-256 链式事件用于包内一致性与可重放核验，不替代外部司法存证。
