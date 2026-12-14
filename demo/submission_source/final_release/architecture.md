# 论衡（LunHeng）系统架构设计（Flagship V6）

## 1. 架构设计目标

科研作者从单次论文校对走向真实投稿生产力面临四重结构性瓶颈：
1. **证据黑盒化与修订失同步**：传统工具难以区分直接证据、间接线索、反证冲突与证据缺口，且作者修订论文后旧证据和审稿回复极易静默失效；
2. **静态规划缺少自治与审批边界**：固定脚本无法依据中期核查发现动态重规划，也缺少敏感动作人工审批关口（HITL）与硬预算上限；
3. **跨项目上下文污染与评测空心化**：缺乏多项目严格隔离与可重复的冻结多模式科研 Benchmark；
4. **桌面端体验与安全纵深**：原生桌面内嵌 WebView2 需解决 Win32 刷新闪烁，外部论文输入需防范 Prompt Injection。

论衡 Flagship V6 构建了 **双轨可信科研智能体平台架构（Dual-Track Trustworthy Scientific Workspace Architecture）**，将轨道 A 确定性事实/证据智能内核、轨道 B 自主动态重规划与 WorkSwarm 蜂群、多项目严格隔离、安全纵深与多端统一入口融为完整闭环。

## 2. 总体系统架构与分层说明

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  多端现代极简交互层（Flagship Studio V6 Web · 原生桌面内置 WebView2 · CLI · FastMCP）   │
│  [阅读器 Pro Max(多关键词/选中5动作浮条/段落批注/专注)] [Ctrl+K 自然语言命令路由]       │
│  [五桶证据智能 & 12类图谱 & 跨版本失效] [V6 动态重规划控制台 & HITL审批] [15案例评测台] │
│  [多项目严格隔离时间线 & 5态刊物模板行动计划] [论衡.exe: WS_CLIPCHILDREN + 零重建防闪烁] │
└──────────────────────────────────────┬─────────────────────────────────────────────────┘
                                       │ Loopback HTTP / Desktop IPC / CLI / FastMCP (stdio)
┌──────────────────────────────────────▼─────────────────────────────────────────────────┐
│  安全纵深、多格式解析与项目级隔离存储层（security_audit / ingest / projects_store）     │
│  · 双语 5 类 Prompt Injection 扫描 + <untrusted_manuscript_data> 原文不可变隔离包裹     │
│  · 多文件 LaTeX ZIP 纯内存展开（防路径穿越/符号链接/宏执行）+ 文件 SHA-256 + 坐标映射   │
│  · SQLite WAL 项目级隔离（projects / project_timeline_events / project_annotations /    │
│    venue_custom_templates / v6_agent_runs / v6_benchmarks / experience）                │
└─────────────────────┬───────────────────────────────────────────┬──────────────────────┘
                      │ 轨道 A：确定性事实与证据智能内核           │ 轨道 B：openJiuwen 自主智能体引擎
┌─────────────────────▼──────────────────────┐   ┌────────────────▼──────────────────────┐
│ openJiuwen Core Workflow 并行图            │   │ openJiuwen ReActAgentEvolve           │
│ · 5 类确定性规则专家 + 只读 facts_hash     │   │ + 7 个原生 LocalFunction（含引文连接器）│
│ · evidence_engine 五桶证据与7要素可信度    │   │ + VerbatimEvidenceRail 逐字证据护栏   │
│ · 12 类节点知识图谱 + 8 类跨版本失效检测   │   │ + ContextEngineConfig 上下文窗口治理  │
│ · venue_templates 5 态差距与 4 阶段计划    │   │ + LLMCallOperator + 4项 A/B 回归门禁  │
│ · patch_workbench 内存沙盒试修复算         │   │ + tool_registry (12工具) + Kahn 环检测│
│ · v6_benchmark_suite 15 案例四模式评测     │   │ + agent_orchestrator_v6 动态重规划/HITL│
└─────────────────────┬──────────────────────┘   └────────────────┬──────────────────────┘
                      └──────────────────────┬────────────────────┘
                                             ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│  WorkSwarm 双轨协同蜂群（隔离环境 .workswarm-venv · SwarmFlow Engine）                   │
│  Phase 1 map_parallel(5规则) → Phase 2 parallel+agent(4角色盲审, 4厂商异构路由)         │
│  → Phase 3 逐字证据闸门(隔离 span_unbound) → Phase 4 verify(一票否决反事实矩阵)          │
│  → Phase 5 human() WAL 暂停/0重复恢复 + BudgetLedger 令牌熔断 → Phase 6 定向复核         │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

## 3. V6 核心子系统架构详述

### 3.1 Evidence Intelligence Engine 与跨版本失效（`prototype/evidence_engine.py`）
- 直接构建于 `consistency_network.analyze_consistency_network` 之上（零重复造轮子），为每条主张产出 **5 类证据桶**（`direct_evidence`、`indirect_evidence`、`contradictory_evidence`、`missing_evidence`、`unverified_evidence`）与 **7 要素可解释可信度**（`has_direct_verbatim_basis`、`deterministic_rule_checked`、`source_reliability`、`context_bias_warning`、`has_counterevidence`、`citation_error_detected`、`requires_human_confirmation`），缺证时明确输出 `证据不足，暂不能确认`。
- 构建 12 类节点交互图谱（`claim` / `evidence` / `counter_evidence` / `citation` / `figure` / `table` / `method` / `result` / `conclusion` / `issue` / `revision` / `reviewer_comment`），每条边均携带真实溯源依据。
- `detect_evidence_invalidation` 对比修订前后稿件、工单与审稿回复，确定性检出 8 类失效事件并生成定向复核负载（`auto_close_allowed: False`）。

### 3.2 12 工具能力注册中心与动态重规划编排器（`tool_registry.py` + `agent_orchestrator_v6.py`）
- `ToolCapabilityRegistry` 声明式注册 12 项真实能力（8 项 V5 工具 + `evidence_intelligence`、`evidence_invalidation`、`venue_gap_analysis`、`human_confirmation_gate`），通过 Kahn 拓扑算法执行环检测、缺失依赖校验与并行层拆解；最小化便携运行时缺失可选 `fastmcp` 时自动无缝降级内置 `DOCUMENT_SCHEMA`。
- `V6AgentRunStore`（SQLite WAL `v6_agent_runs`）支持 `project_id` 隔离、`idempotency_key` 防重、**运行中动态重规划**（如 `deterministic_audit` 检出确认高风险后自动增补 `evidence_intelligence` 与 `human_confirmation_gate` 并记录 `replan_history`）、HITL 审批暂停/恢复、硬预算上限熔断（`max_tool_calls` / `max_wall_s` / `max_model_calls` / `max_retries`）与故障 0 重复计算恢复。

### 3.3 多项目严格上下文隔离、投稿模板与阅读器 Pro Max
- `project_timeline.py` 在 `projects.sqlite3` 增量建立 `project_timeline_events`、`project_annotations`、`project_settings`，所有读/写/删操作均强制校验 `project_id` 归属（跨项目删除返回 `404`）。
- `venue_templates.py` 管理内置参考模板（`generic_preprint_v1`、`nature_portfolio_ref_v1`、`acl_arr_nlp_ref_v1`，显式携带 `source`/`version`/`updated_at`/`template_authority=reference_guide`）与项目隔离自定义模板，输出 5 态差距分析与 4 阶段依赖行动计划（工作量显式标注为`预估值`）。
- `v6_reader_max.js` 与 `v5_reader_pro.js` 互补，实现多关键词高亮、阅读进度与最近 6 条跳转历史、专注模式、项目级段落批注及选中文本 5 快捷动作浮条。

### 3.4 桌面内置 WebView2 防闪烁根因架构（`desktop_webview2.py` + `desktop_web.py` + `desktop_app.py`）
- 根因定位并修复 Windows 原生桌面点击闪烁三大链路：① `desktop_web.py` 将 `_rebuild_toolbar()` 改为原地更新 `ttk.Button` 样式（主题/字号未变时零组件销毁、零高度塌陷、零焦点丢失）；② `desktop_webview2.py` 在挂载 WebView2 前对宿主机 Tk `viewport` HWND 应用 Win32 `WS_CLIPCHILDREN | WS_CLIPSIBLINGS` 并缓存尺寸避免冗余 `wv2_resize`；③ `desktop_app.py` 的 `atomic_redraw()` 在 WebView2 活跃时跳过 `WM_SETREDRAW(FALSE)` 与 `RDW_ERASE`，避免 `WM_ERASEBKGND` 穿透闪屏。

## 4. 全量核心 HTTP API 与多端接口总览

| 接口层 | 端点 / 方法 | 核心职责 |
| --- | --- | --- |
| **V6 证据智能与失效 REST** | `POST /api/v6/evidence-intelligence`、`POST /api/v6/evidence-invalidation` | 五类证据桶、7 要素可信度、12 类节点图谱；8 类跨版本证据失效检测与 QASPER 一键对照 |
| **V6 工具注册与动态重规划 REST** | `GET /api/v6/tools`、`GET/POST /api/v6/agent/runs`、`GET /api/v6/agent/runs/{id}`、`POST /api/v6/agent/runs/resume\|replan\|cancel` | 12 工具能力清单、Kahn 无环规划、运行中动态重规划、HITL 人工审批、预算控制与 0 重复恢复 |
| **V6 冻结 Benchmark REST** | `GET /api/v6/benchmark/cases`、`POST /api/v6/benchmark/run`、`GET /api/v6/benchmark/history`、`POST /api/v6/benchmark/compare` | 15 案例冻结集元数据、实时四模式对照评测、SQLite 历史持久化与版本回归对比 |
| **V6 项目隔离、批注与投稿模板 REST** | `GET /api/v6/project-context`、`GET/POST /api/v6/project-timeline`、`GET/POST/DELETE /api/v6/annotations`、`GET/POST /api/v6/venue-templates`、`POST /api/v6/venue-gap-analysis` | 项目级严格隔离上下文、真实科研时间线、段落批注、参考/自定义刊物模板 5 态差距与行动计划 |
| **V6 安全审计与注入防御 REST** | `GET /api/v6/security-audit`、`POST /api/v6/prompt-injection-scan` | 6 项安全不变量在线自检与外部文档双语 5 类 Prompt Injection 实时检测 |
| **V1–V5 全量兼容 REST** | `/api/import`、`/api/review`、`/api/recheck-changes`、`/api/projects*`、`/api/submission-readiness`、`/api/consistency-network`、`/api/agent/investigate`、`/api/agent/plan*`、`/api/agent/command-route`、`/api/agentic-workflow/*`、`/api/experience*`、`/api/evolution/ab-evaluate`、`/api/sandbox-patch-recheck`、`/api/swarm-debate-matrix`、`/api/sessions/compare`、`/api/rebuttal-draft`、`/api/ecosystem-telemetry`、`/api/rail-sandbox`、`/api/connector-sandbox` | 完整兼容保留 V1–V5 全部确定性核查、沙盒试修、回复信、蜂群、A/B 门禁与生态沙盒链路 |
| **桌面原生桥 · CLI · FastMCP** | `webview2_host.dll` + `prototype/cli.py`（含 `readiness` / `report`）+ `prototype/mcp_service.py`（6 核心确定性 MCP 工具） | Windows 0ms 防闪烁内嵌工作室、终端流水线与零密钥离线 stdio MCP 工具服务 |

## 5. 边界与安全约束

- 仅监听本机回环地址；外部论文/PDF/引文视为不可信数据，进入任意 LLM 链路前经 `security_audit.scan_prompt_injection` 扫描并以 `<untrusted_manuscript_data>` 包裹；密钥仅存 Windows DPAPI 或本地环境变量，绝不入仓。
- 不支持扫描 PDF OCR、深度统计模型重训、无依据综合打分或学术不端裁决；所有启发式扫描、参考模板与工作量预估均严格显式标注边界。
