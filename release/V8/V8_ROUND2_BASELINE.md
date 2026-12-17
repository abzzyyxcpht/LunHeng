# 《论衡 LunHeng》V8.0 Round 2 真实基线审计报告（V8_ROUND2_BASELINE）

- **审计时间**：2026-12-17
- **受保护正式版本（V7.0.0 — 永久不可变）**：
  - Git Tag：`v7.0.0`（Annotated Tag `6efe95bfb05628ed358bbb7427fd4d3143baf0b4` → Commit `76a39cdc6a256dafab8b361a3153d16f57945e76`）
  - 正式校验清单：`release/V7/SHA256SUMS.txt` **360/360 PASS（bad=0）**
  - 正式比赛提交包：`决赛交付/DEMO-不爱吃冻梨队-论衡.zip` SHA-256 `51b74607c2283b47feebf76380c48886252874616cfabc6f3d97160fac37c577`
- **V8 Round 1 起点基线**：
  - 分支：`feature/v8-next-generation`（Commit `73fc8bddee7108b3b5946b945ebf244dfc985224`）
  - V8 Round 2 开发分支：`feature/v8-round2`（从 `73fc8bd` 直接切出，严格运行于隔离工作树 `v8-worktree/`）

---

## 一、现有模块真实盘点（复用 / 扩展 / 新建边界）

| 领域 | 现有模块（V5–V8 Round 1） | 当前真实能力与验证状态 | Round 2 策略（复用 / 扩展 / 新建） |
| --- | --- | --- | --- |
| **开放科研数据（方向 A）** | `open_research_provenance.py`, `open_research_adapter.py`, `open_dataset_benchmark.py` | 5 适配器、反 SSRF/反付费墙、WAL 审计链、18 条实采快照、16/16 基准 PASS | **复用与集成**：作为文献专家与质量引擎溯源支撑，不破坏接口 |
| **多模态图表 V2（方向 B）** | `multimodal_figure_v2.py` + 12 科学图表资产 | 11 类图表、5 级数值溯源、5 段联合推理、纯标准库 PNG 降级、14/14 基准 PASS | **复用与集成**：接入数据与图表专家及阅读器 V3 上下文联动 |
| **跨论文证据网络 V2（方向 C）** | `cross_paper_network_v2.py` | 8 层实体、6 类非朴素冲突、7 信号独立性（「独立性未确认」）、14/14 基准 PASS | **复用与联动**：作者修订定向复核后自动更新跨论文证据网络 |
| **深层科研质量（方向 D 基础）** | `deep_quality_engine.py`, `consistency_network.py`, `submission_readiness.py`, `venue_templates.py` | V7 含 6 类主张风险、4 类统计边界、8 维复现缺口、12 区一致检查；但**无五大学科版本化规则包、无候选规则人工审批门禁、无系统化研究设计审查、无 6 级结论强度评级与 10 维科研质量独立评估** | **复用底座 + 新建 `quality_rules/` 5 学科包 + 新建 `scientific_quality_v2.py`**：保留 V7 100% 兼容 |
| **多智能体与工作流（方向 E 基础）** | `agent_orchestrator_v6.py`, `tool_registry.py`, `jiuwen_swarm.py`, `jiuwen_rails.py`, `expert_panel.py`, `debate_matrix.py`, `llm_bridge.py` | 具备 16 工具规划器（15/15）、WorkSwarm IPC 隔离执行、`VerbatimEvidenceRail`、DPAPI 凭据状态；但**无 7 类科研专家契约、无风险驱动动态专家路由器、无 5 阶段独立反方审查引擎、无“同源/同模型不计独立证据”自动审计、无非多数投票冲突裁决器** | **复用工具/护栏/WorkSwarm/凭据桥 + 新建 `expert_collaboration_v2.py`**：真实轨迹与 honest 离线/阻塞状态分离 |
| **阅读器与工单（方向 F 基础）** | `web/v5_reader_pro.js`, `web/v6_reader_max.js`, `web/v8_research_engine.{js,css}`, `web/navigator.js`, `web/draft.js`, `triage.py`, `project_knowledge_space.py` | 现有阅读器嵌于旧主视图，工单仅 4 态（`confirmed/unverified/resolved` + triage）；`v8_research_engine.js` 在状态更新时全量替换 `root.innerHTML`，存在重绘失焦与点击闪烁风险；**缺少独立双栏同步阅读器 V3、缺少 11 态工单 V2 严格状态机、缺少科研决策记忆/修订影响图/可解释决策面板** | **新建后端 `ticket_workflow_v2.py` & `research_innovations_v2.py` + 新建无闪烁增量 DOM 渲染前端 `web/v8_workspace_v3.{js,css}`** |
| **HTTP / CLI / MCP** | `server.py`, `v8_api_bridge.py`, `cli.py`, `mcp_service.py` | 已有 7 条 `/api/v8/*` 与 4 条 V8 CLI 子命令；FastMCP 6 工具 100% 一致 | **增量扩展**：新增 `/api/v8/quality/*`、`/api/v8/experts/*`、`/api/v8/tickets/*`、`/api/v8/workspace/*` 及 7 条 CLI 子命令，零破坏旧契约 |
| **数据库（SQLite WAL）** | `sessions.sqlite3`, `projects.sqlite3`, `experience.sqlite3`, `agent_tasks.sqlite3`, `v6_benchmarks.sqlite3`, `open_research_cache.sqlite3` | 全部 V7 表保持完好；Round 1 新增独立 `open_research_cache.sqlite3` | **独立 WAL 隔离扩展**：Round 2 新增 `v8_quality_rules.sqlite3`、`v8_expert_runs.sqlite3`、`v8_workspace_v2.sqlite3`，绝不改写 V7 表结构 |

---

## 二、已确认的外部条件与诚实阻塞（Round 2 持续诚实登记）

1. **在线模型余额与密钥阻塞**：本机 DPAPI 配置的 `MiniMax-M3.1-Flash-Preview` 在真实外网调用时返回 `HTTP 402 insufficient_balance_error`，DeepSeek / Qwen / OpenAI / Anthropic 密钥未配置。Round 2 所有专家与质量引擎默认在离线确定性轨道运行，如实记录 `execution_mode='offline_deterministic'`、`model_calls=0`、`tokens_reported=None`、`cost_usd=None`，**绝不伪造任何在线模型调用、Token 或费用**。
2. **用户可用性研究**：仍处于 `Pending User Study`，不在 Round 2 伪造真实科研用户反馈。
3. **按钮点击闪烁根因排查（Section 5.5）**：
   - 审计现有前端发现两类真实根因：
     1. 全容器 `root.innerHTML = ...` 整体替换导致 DOM 节点销毁重建、按钮焦点丢失、触发器重复绑定与过渡动画重播；
     2. 多个 `MutationObserver` / 事件监听未做细粒度区域隔离，点击按钮触发同级区域不必要重绘。
   - Round 2 `v8_workspace_v3.js` 采用**固定容器骨架 + 局部槽位更新 + 根容器单一事件委托 + 滚动位置/焦点保留**架构，从根因消除闪烁。
