# 《论衡 LunHeng》V8.0 Round 3 — 变更日志 (CHANGELOG)

## [V8.0-Round3] — 2026-12-17（分支 `feature/v8-round3-competition-excellence`）

基于 V8 Round 2 基线提交 `a1463bb4b36d3b6c181dc624bcb4b6418df26fed` 在独立 worktree（`v8-round3-worktree`）演进，V7.0.0 与历史基线零修改。

### Added（新增能力）
- **Benchmark V3 与主动误差分析（Direction A）**：
  - 新增 `demo/prototype/v8_benchmark_v3.py`，涵盖 14 个真实/受控全链路科研工作流案例（覆盖全部 5 大学科与 14 阶段）、12 个对抗性场景（`ADV-01`–`ADV-12`）、11 项强制评估指标（0 分母诚实输出 `null`）与 12 项未修改真实引擎主动误差探针（`EA-01`–`EA-12`）。
  - 新增 34 项离线自动化测试 `test_v8_round3_benchmark_and_adversarial.py`（含静态防硬编码、动态 ID 随机化、内容变异翻转测试）。
  - 新增 HTTP 路由 `GET/POST /api/v8/benchmarks/v3` 与 CLI 子命令 `v8-benchmark-v3`。
- **Agent 轨迹透明化、10 要素判断面板与 12 幕真实论文演示（Direction C）**：
  - 新增 `demo/prototype/agent_trace_observability_v3.py`，提供 `build_agent_trace_explorer`、`build_scientific_judgment_panel_v3`（`hidden_chain_of_thought_fabricated=False`）、`ReadOnlyDocumentHashCache`、`audit_agent_runtime_efficiency`、`DemoRunRecorder`（SHA-256 WAL 账本）与 `run_12act_real_paper_demo`（4 种容灾模式 × 12 幕 = 48 幕全通）。
  - 新增 6 个 API 路由（`GET /api/v8/workspace/public-papers`、`GET /api/v8/trace/demo-sessions`、`POST /api/v8/trace/explorer`、`POST /api/v8/trace/judgment-panel`、`POST /api/v8/trace/efficiency`、`POST /api/v8/trace/demo-12act`）与 2 条 CLI 子命令（`v8-trace-explorer`、`v8-demo-12act`）。
  - 新增第 5 个持久化工作空间标签页 **「Agent 轨迹与 12 幕演示」**，以及 24 项自动化测试 `test_v8_round3_trace_and_demo.py`。
- **稳定性压测、10 操作性能基准、洁净部署与生态审计工具链（Directions D/E/F）**：
  - 新增 `demo/tools/run_v8_round3_stability_perf_sec.py`、`demo/prototype/tests/test_v8_round3_security_and_resilience.py`（15/15 PASS）。
  - 新增 `demo/tools/verify_v8_round3_clean_deploy.py`（12 步中文+空格隔离洁净部署 + 5 项只读 Windows 便携运行时兼容验证）。
  - 新增 `demo/tools/audit_v8_round3_ecosystem.py` 及第 7 套可复用 openJiuwen Agentic Hub 生态资产 `scientific-quality-v2-skill.zip`（v1.0.0，导出 3 个原生 `LocalFunction` 工具）。
  - 新增 Playwright 真实浏览器验收脚本 `demo/tools/verify_v8_round3_e2e.py`（22/22 PASS，5 视口 `0px` 溢出）。

### Changed（体验打磨与工程优化 — Direction B）
- **阅读器 V3 (`v8_workspace_v3.js` / `v8_workspace_v3.css`)**：新增真实 CC BY 4.0 长论文（QASPER 12 页 / SciFact 全文）一键载入与溯源横幅、双栏宽比切换（平衡/阅读优先/审阅优先）、全文搜索命中计数与上下跳（`mark.active-hit`）、段落结构化 `Table/Figure/p/F1` 徽标、行内/双栏并排 Diff 切换、独立滚动位置持久化恢复。
- **工单 V2 中心**：新增八问题一屏速览矩阵（`.v8w-q8-grid`）、11 态状态释义条与 10 要素可解释判断面板直达按钮。
- **全局命令面板 (`navigator.js`)**：增强 `Ctrl+K` / `Ctrl+Shift+F`，接入最近科研项目、V8 工单 V2、阅读器 V3 章节快跳、Agent 轨迹浏览器与 QASPER 真实论文载入快捷操作。

### Fixed（Round 3 审计中主动发现并修复的真实缺陷）
- **安全修复 `R3-SEC-01`（High）**：`v8_api_bridge.py:handle_v8_open_research_fetch` 阻断 `user_authorized_context.file_path` 读取受控公开目录之外任意本地 OS 文件（HTTP 403 `local_file_path_blocked`）。
- **安全修复 `R3-SEC-02`（High）**：`v8_api_bridge.py:handle_v8_figures_v2_analyze` 阻断 `document.figures[].path` 绝对路径与 `..` 目录遍历（HTTP 400）。
- **安全修复 `R3-SEC-03`（Medium）**：`server.py:do_GET /api/v7/project-space/memory` 修复误删除逻辑，改为返回 HTTP 405 Method Not Allowed（完整保留 `do_DELETE`）。
- **前端视觉审校修复（2 项）**：`refreshTicketsMetadata()` 补传 `manuscript_key` 消除切换稿件时跨稿件工单混显；10 要素面板 `original_claim` 兼容读取 `oc.text` 完整显示原文论断。
