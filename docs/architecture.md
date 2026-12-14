# 论衡（LunHeng）系统架构设计

## 1. 架构设计目标

科研论文投稿前自查面临一对固有矛盾：**纯规则脚本无法理解自然语言语境限定**（例如 CASIMIR 论文同一句中以 `large test` 与 `small test` 区分两个测试子集），而**纯大模型审稿存在引文幻觉、数值算错、多数决抹平反证以及越权拍板风险**。

论衡设计并实现了**双轨可信智能体架构（Dual-Track Trustworthy Agent Architecture）**：
- **轨道 A（确定性事实内核）**：按可复算规则校验数据划分、混淆矩阵、正文/表格数值区间、文献元信息与来源文件 SHA-256 哈希，建立独立于模型观点的权威工单基线；
- **轨道 B（openJiuwen 自主推理与双轨协同蜂群）**：以原生 `ReActAgentEvolve`、`VerbatimEvidenceRail`、`WorkSwarm SwarmFlow` 与 `LLMCallOperator` 承担深度工具调查、4 角色盲审、逐字补丁生成与人机共治自演进，**模型意见仅作证据化候选参考，绝不自动关闭确定性工单**。

## 2. 总体系统架构与分层说明

```text
┌──────────────────────────────────────────────────────────────────────────────────┐
│  多端交互层（Flagship Studio v2 浏览器 · Windows 原生桌面内置 WebView2 · CLI · MCP）│
│  [一键实稿+智能阅读] [ReAct 抽屉] [Swarm SVG拓扑] [五维雷达/2跳图谱] [护栏攻防沙盒] │
│  [论衡.exe 内置 webview2_host.dll：Ctrl+Shift+S / F6 0ms 保态切换 + 主题双向同步]  │
└────────────────────────────────────┬─────────────────────────────────────────────┘
                                     │ Loopback HTTP / Desktop IPC / FastMCP (stdio)
┌────────────────────────────────────▼─────────────────────────────────────────────┐
│  材料导入与来源映射层（ingest / latex_project / tables / computed_facts）          │
│  Word · 单/多文件 LaTeX ZIP（安全内存展开）· Markdown · 文字 PDF · 逐行实验 CSV    │
│  → 统一 Document 快照 + 文件 SHA-256 + 源码起止行号 / 单元格网格坐标 + 只读事实表   │
└───────────────────┬─────────────────────────────────────────┬────────────────────┘
                    │ 轨道 A：确定性权威基线                   │ 轨道 B：openJiuwen 智能体引擎
┌───────────────────▼────────────────────┐   ┌────────────────▼────────────────────┐
│ openJiuwen Core Workflow 并行图        │   │ openJiuwen ReActAgentEvolve         │
│ (Workflow / WorkflowComponent)         │   │ + 6 个原生 LocalFunction 工具        │
│ 5 类确定性规则专家：                   │   │ + VerbatimEvidenceRail 逐字护栏     │
│ · data（数据划分）· statistics（复算）  │   │ + ContextEngineConfig 上下文治理    │
│ · scope（范围）   · references（引文）  │   │ + LLMCallOperator 提示词自演进      │
│ · ledger（数值一致性账本）              │   └────────────────┬───────────────────┘
└───────────────────┬────────────────────┘                    │
                    └────────────────────┬────────────────────┘
                                         ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│  WorkSwarm 双轨协同蜂群（隔离环境 .workswarm-venv · SwarmFlow Engine）             │
│  Phase 1 map_parallel(5规则) → Phase 2 parallel+agent(4角色盲审, JSON Schema)     │
│  → Phase 3 逐字证据闸门(隔离 span_unbound) → Phase 4 verify(一票否决保留分歧)      │
│  → Phase 5 human() WAL 暂停/0重复恢复 + BudgetLedger 令牌熔断 → Phase 6 定向复核   │
└────────────────────────────────────┬─────────────────────────────────────────────┘
                                     │
┌────────────────────────────────────▼─────────────────────────────────────────────┐
│  本地安全、多协议模型桥与持久化层（零密钥入仓）                                    │
│  · openjiuwen.core.foundation.llm（OpenAI 兼容 / Anthropic：ModelArts/DeepSeek等） │
│  · academic-citation-connector（Crossref DOI / arXiv Atom 只读抗 SSRF 元信息核验） │
│  · Windows DPAPI 密钥保险箱（%LOCALAPPDATA%\LunHeng\api.key）                      │
│  · SQLite WAL（会话历史 + 可审签经验库 + 演进提案）· SHA-256 审计链与 HTML/MD 报告  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

## 3. 多格式安全源稿解析与原生桌面内置工作室架构

### 3.1 多文件源稿解析与安全防线
- `latex_project.py` 与 `latex_import.py` 仅在纯内存中静态解析 `.zip` 中的 `\input`、`\include`、`\subfile` 引用图，**绝不调用 TeX 编译器或执行任意宏命令**。
- 展开后的正文与表格精确保留 `source_path`、文件 SHA-256、起止行号及 `source_cells` 网格坐标。
- 对路径穿越、符号链接、加密压缩包、循环引用、缺失子文件、异常压缩比及超限体积实施原子拒绝，失败导入不破坏当前会话。

### 3.2 原生桌面内置 WebView2 研究工作室（`webview2_host.dll`）
- 传统 Tkinter 桌面端依赖外部浏览器跳转导致上下文割裂；而直接用 Python `ctypes` 编写 WebView2 COM 回调会因 Edge IPC 线程触发 CPython GIL 崩溃。
- 论衡采用自研 **125 KB 零外部依赖 C++17 原生 COM 宿主**（`demo/prototype/native/webview2_host.cpp` → `webview2_host.dll`），严格遵循 COM vtable 布局并在 C++ 层处理异步回调与无锁状态字，由 Python 主线程（`desktop_webview2.py` + `desktop_web.py`）安全轮询与尺寸同步：
  - 将「研究工作室」升级为桌面一级内置视图（`Ctrl+Shift+S` / `F6` / 命令面板随时切换）；
  - 后台保活 WebView2 实例实现 **0ms 零重载切换**，打开原生设置/助手弹窗时自动协调 HWND Z-order，同时支持一键同步桌面当前稿件与明暗主题双向联动（`window.lunhengEmbedded` 桥接）。

## 4. 双轨 Agent 编排与执行机制

### 4.1 自主证据调查员（`prototype/jiuwen_investigator.py`）
- 基于 `ReActAgentEvolve`、`ReActAgentConfig` 与 `ContextEngineConfig` 注册 **7 个原生 `LocalFunction`**：`inspect_manuscript_span`、`compute_verified_facts`、`run_deterministic_check`、`search_counterevidence`、`query_audit_experience`、`propose_verbatim_patch` 及直接接入自 `academic-citation-connector` 的第 7 工具 `verify_citation_metadata`（只读离线元信息核验与抗 SSRF 护栏）。
- 默认纯本机运行；仅在作者对当前任务显式勾选外发同意后，才向选定端点发送本次问题、检索证据与所选经验。工作区切稿时基于会话版本隔离迟到响应。

### 4.2 框架级护栏 `VerbatimEvidenceRail`（`prototype/jiuwen_rails.py`）
- 直接继承 `openjiuwen.core.single_agent.rail.AgentRail` 并通过 `await agent.register_rail(rail)` 接入：
  - `before_tool_call`：工具白名单校验 + 最大调用步数（`max_tool_calls=8`）熔断；
  - `after_tool_call`：脱敏潜在凭据回显并记录毫秒级工具执行轨迹；
  - `after_model_call`：记录单轮规划、耗时与服务返回的 token 用量；
  - `after_invoke` + `audit_citations()`：逐字核验全部候选引文（未匹配项转入 `rejected_citations` 并标记 `span_unbound`），对预设越权结案/录用措辞生成阻断告警。

### 4.3 WorkSwarm 双轨协同蜂群（`prototype/swarmflow/lunheng_agentic_swarm_flow.py`）
- 运行在独立隔离解释器 `.workswarm-venv`（`workswarm 0.2.7` + `openjiuwen 0.1.19`），经 JSON IPC 子进程隔离依赖和凭据：
  1. `map_parallel` 并行执行 5 类确定性规则基线；
  2. `parallel` + `agent(schema=BLIND_SCHEMA)` 并行调度 4 位语义专家盲审（彼此不可见，防止从众锚定）；
  3. 逐字证据闸门拦截并隔离 `span_unbound` 幻觉候选项；
  4. `verify(Reviewer(kind='verdict'))` 对通过闸门的前 3 项候选执行跨角色质询，保留任何 `fail` 票形成完整分歧对照卡；
  5. `human(label='author_revision')` 触发真实 `WorkflowAborted(reason='pause')` 落盘 `journal.json` / `journal.json.wal`，作者补证恢复后从 WAL 原生重放已完成盲审与质询（**0 次重复模型调用**）；
  6. `BudgetLedger` 按返回用量记账并检查剩余额度，预算不足时将剩余候选保留为待人工核对，随后仅对受修订影响的规则执行定向复核。

## 5. 上下文管理、可审签经验记忆与自演进

- `prototype/audit_experience.py` 以 SQLite WAL 持久化维护 `experiences` 与 `evolution_proposals` 表，允许作者将常见误报限定词（如 `large test` vs `small test`）或领域口径沉淀为结构化经验。
- 系统根据经验与调查轨迹生成待审 Diff 提案；作者审阅并批准后，原生 `openjiuwen.core.operator.LLMCallOperator.set_parameter("system_prompt", ...)` 将新指引注入同一数据目录后续稿件调查，支持一键撤回与版本计数追踪。

## 6. 核心接口设计

| 接口层 | 端点 / 方法 | 核心职责 |
| --- | --- | --- |
| **源稿与核查 REST** | `GET /api/fixtures`、`POST /api/load-fixture`、`POST /api/import-document`、`POST /api/review`、`POST /api/recheck` | 实稿一键载入、多格式安全导入、确定性双轨预审与修订定向复核 |
| **自主调查 REST** | `POST /api/agent/investigate` | 触发 `ReActAgentEvolve` + `VerbatimEvidenceRail` 深度调查与逐字 Diff 生成 |
| **双轨蜂群 REST** | `POST /api/agentic-workflow/start`、`POST /api/agentic-workflow/respond`、`GET /api/agentic-workflow/status` | 启动 WorkSwarm 双轨蜂群、WAL 人工关口恢复与分歧/预算查询 |
| **记忆与自演进 REST** | `GET/POST/DELETE /api/experiences`、`POST /api/evolution/propose`、`POST /api/evolution/approve`、`POST /api/evolution/rollback` | 经验库 CRUD、`LLMCallOperator` 提示词 Diff 提案生成、批准与回滚 |
| **v4 试修/辩论/门禁/对比 REST** | `POST /api/sandbox-patch-recheck`、`POST /api/swarm-debate-matrix`、`POST /api/evolution/ab-evaluate`、`POST /api/sessions/compare` | 内存沙盒试修复算与 `.patch` 导出、多数决 vs 一票否决反事实矩阵、自演进 4 项 A/B 回归门禁、跨版本 SHA-256 演进对比 |
| **审稿回复信与实测回放 REST** | `POST /api/rebuttal-draft`、`GET /api/benchmark-telemetry` | 确定性逐点审稿回复信生成（中/英/LaTeX + `[E#]` 锚点 + Diff）与真实 12 步轨迹/语料/长稳遥测 |
| **生态与护栏沙盒 REST** | `GET /api/ecosystem-telemetry`、`POST /api/rail-sandbox`、`POST /api/connector-sandbox`、`GET /api/health` | 实时探测 7 项 SDK + **6 类全满贯 Hub 资产**状态，零密钥驱动真实 `AgentRail` 攻防与连接器抗 SSRF 沙盒 |
| **桌面原生嵌入桥** | `webview2_host.dll`（`wv2_create/navigate/resize/eval_js/set_visible/destroy`）+ `window.lunhengEmbedded` | 零 GIL 冲突原生 WebView2 嵌入、视图直跳、桌面稿件热加载与主题同步 |
| **标准 MCP 工具服务** | `prototype/mcp_server.py`（FastMCP stdio / Native MCP） | 向外部 IDE/Agent 暴露确定性核查、事实复算与 `academic-citation-connector` 工具 |

## 7. 项目核心目录结构

```text
LunHeng/
└── demo/
    ├── prototype/
    │   ├── server.py                 # Loopback HTTP API、安全隔离与静态工作台服务
    │   ├── jiuwen_adapter.py         # openJiuwen Core Workflow 5 规则并行图编排
    │   ├── jiuwen_investigator.py    # ReActAgentEvolve + 6 LocalFunction + ContextEngineConfig
    │   ├── jiuwen_rails.py           # 继承原生 AgentRail 的 VerbatimEvidenceRail 护栏
    │   ├── audit_experience.py       # SQLite WAL 经验记忆库 + LLMCallOperator 自演进
    │   ├── llm_bridge.py             # openjiuwen.core.foundation.llm 多协议安全模型桥
    │   ├── rebuttal_composer.py      # 逐点审稿回复信确定性编排（中/英/LaTeX + [E#] 锚点 + Diff）
    │   ├── patch_workbench.py        # 内存沙盒试修、确定性即时复算、回归检测与统一 .patch 生成
    │   ├── debate_matrix.py          # 多数决 vs 一票否决反事实矩阵、4×N 投票分析与异构角色路由校验
    │   ├── evolution_arena.py        # 4 项确定性自演进 A/B 回归门禁（含越权/宽松退化拦截与 SHA-256 回执）
    │   ├── version_compare.py        # 跨会话/跨版本冲突收敛对比与源文件 SHA-256 变更审计单
    │   ├── connector_probe.py        # academic-citation-connector 核心桥接、第 7 工具与抗 SSRF 沙盒
    │   ├── benchmark_panel.py        # 8 篇语料/30 分钟长稳/12 步实测轨迹回放只读遥测聚合
    │   ├── ecosystem_telemetry.py    # 7 项 SDK / 6 类全满贯 Hub 资产遥测 + 零密钥护栏沙盒引擎
    │   ├── swarmflow/                # WorkSwarm SwarmFlow 双轨协同蜂群工作流定义
    │   ├── native/webview2_host.cpp  # 125KB 零依赖 C++17 Edge WebView2 原生 COM 宿主
    │   ├── desktop_*.py              # Windows 原生工作台与内置研究工作室无缝切换层
    │   ├── web/                      # Flagship Studio v4（沙盒试修、辩论矩阵、A/B 门禁、版本对比、回复信、评委导览）
    │   └── tests/                    # 后端、桌面、生态 API 与模型桥自动化回归套件
    ├── ecosystem/                    # 6 类全满贯零 UI Agentic Hub 可复用资产（含 SKILL.md 与自检脚本）
    │   ├── research-source-audit/            # Skill
    │   ├── verbatim-evidence-rail-plugin/    # Plugin
    │   ├── evidence-gated-review-swarm/      # SwarmSkill
    │   ├── academic-citation-connector/      # Connector
    │   ├── scientific-reproducibility-expert/ # Expert（单领域专家）
    │   └── research-audit-expert-team/       # Expert Team
    ├── evidence/                     # 开放论文评测、历史联网实测、30 分钟长稳与 5 项资产自检回执
    ├── tools/                        # 1080P 录屏、18 页 PPTX 构建、视觉回归与提交包组装校验器
    ├── docker-compose.yml / Dockerfile
    └── setup.ps1 / start.ps1
```

## 8. openJiuwen 框架使用位置总览

| openJiuwen 组件 | 源码接入位置 | 核心链路职责 |
| --- | --- | --- |
| `openjiuwen.core.foundation.llm` | `demo/prototype/llm_bridge.py` | 统一多协议模型客户端（OpenAI 兼容 / Anthropic）与超时/安全约束 |
| `openjiuwen.core.single_agent.ReActAgentEvolve` + `LocalFunction` | `demo/prototype/jiuwen_investigator.py` | 6 工具多步自主调查、反证检索与逐字补丁生成 |
| `openjiuwen.core.single_agent.rail.AgentRail` | `demo/prototype/jiuwen_rails.py`、`ecosystem_telemetry.py` | 全生命周期工具白名单、步数熔断、脱敏、逐字引文审计与越权告警 |
| `openjiuwen.core.context_engine.ContextEngineConfig` | `demo/prototype/jiuwen_investigator.py` | 24 消息滑动预算治理与实时上下文占用追踪 |
| `openjiuwen.core.operator.LLMCallOperator` | `demo/prototype/audit_experience.py` | 作者审签驱动的 `system_prompt` 参数热更新与一键回滚 |
| `openjiuwen.core.workflow.Workflow` / `WorkflowComponent` | `demo/prototype/jiuwen_adapter.py` | 5 类确定性规则专家并行执行图与状态归并 |
| `openjiuwen.agent_teams.workflow.engine.swarmflow`（WorkSwarm） | `demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py` | 双轨蜂群 `map_parallel` + `parallel/agent` + `verify` + `human` WAL + `BudgetLedger` |

## 9. 边界与安全约束

- 仅绑定本机回环地址（Docker 容器内通过 Compose 仅映射宿主机 `127.0.0.1:8770`）；外部端点强制校验协议与域名，密钥仅存于 Windows DPAPI 或本地环境变量，绝不入仓。
- 不支持扫描 PDF OCR、深度统计模型重训或科学创新性裁决；SHA-256 链式事件用于包内一致性与可重放核验，不替代外部司法存证。
