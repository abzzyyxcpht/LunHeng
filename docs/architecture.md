# 论衡（LunHeng）系统架构设计（Flagship V7）

## 1. 架构设计目标

科研作者从单次论文校对走向真实科研生产力面临五重核心工程瓶颈：
1. **文本单模态局限**：真实论文中大量关键数据隐藏在柱状图、折线图、多子图与误差棒中，纯文本检查无法发现图表与正文或表格的潜在冲突；
2. **引文“仅查存在、不查支持”**：核验 DOI 存在无法判断被引文献是否真正支持当前论断，也难以识别研究条件泛化或同团队伪独立来源；
3. **证据黑盒化与修订失同步**：传统工具难以区分直接证据/间接线索/反证/缺失，且修改论文后旧证据、图表映射与审稿回复极易静默失效；
4. **静态规划缺少自治、审批与诚实评测边界**：固定脚本无法根据中期发现动态重规划，缺乏敏感动作 HITL 审批、硬预算与离线/在线严格隔离的基准体系；
5. **跨项目污染、桌面体验与安全纵深**：多篇投稿易串扰，外部论文与恶意 SVG 存在 Prompt Injection/XXE/SSRF 风险，桌面 WebView2 需根治 Win32 刷新闪烁与首启冷加载卡顿。

论衡 Flagship V7 构建了 **双轨多模态可信科研智能体平台架构（Dual-Track Multimodal Trustworthy Scientific Workspace Architecture）**，将确定性事实/多模态/跨文献证据引擎、openJiuwen 16 工具动态重规划与 WorkSwarm 蜂群、项目级知识空间、安全纵深与多端统一入口整合为端到端闭环。

## 2. 总体系统架构与分层说明

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  多端现代极简交互层（Flagship Studio V7 Web · 原生桌面内置 WebView2 · CLI · FastMCP）     │
│  [阅读器 Pro Max + V7 多模态图表/跨论文抽屉] [Ctrl+K 自然语言命令路由]                     │
│  [五桶证据智能 & 统一多模态证据图谱 & 8类跨版本失效] [V7 深度质量 & 项目知识空间]         │
│  [V7 16工具动态重规划 & HITL审批] [4标签纯SVG Benchmark/安全台] [论衡.exe 7.0.0 防闪烁]   │
└───────────────────────────────────────┬──────────────────────────────────────────────────┘
                                        │ Loopback HTTP / Desktop IPC / CLI / FastMCP (stdio)
┌───────────────────────────────────────▼──────────────────────────────────────────────────┐
│  安全纵深、多模态安全解析与项目级隔离存储层（v7_security_compliance / ingest / SQLite）  │
│  · 18 项安全不变量（V6 6项 + V7 12项）：恶意 SVG/XXE 拦截、解压炸弹/像素上限、SSRF 白名单 │
│  · 双语 5 类 Prompt Injection 扫描 + <untrusted_manuscript_data> 原文不可变隔离包裹       │
│  · SQLite WAL 严格 project_id 隔离（projects / timeline / annotations / venue_templates /│
│    project_knowledge_assets / project_research_memory[403作者独占] / v6_agent_runs）      │
└──────────────────────┬───────────────────────────────────────────┬───────────────────────┘
                       │ 轨道 A：确定性事实与多模态/跨文献内核      │ 轨道 B：openJiuwen 自主智能体引擎
┌──────────────────────▼──────────────────────┐   ┌────────────────▼───────────────────────┐
│ openJiuwen Core Workflow + V7 三大科研引擎  │   │ openJiuwen ReActAgentEvolve            │
│ · 5 类确定性规则专家 + 只读 facts_hash      │   │ + 7 原生 LocalFunction（含引文连接器） │
│ · multimodal_figure_engine 图表/误差带核验  │   │ + VerbatimEvidenceRail 逐字证据护栏    │
│ · cross_paper_evidence 5级许可/支持/去重    │   │ + ContextEngineConfig 上下文窗口治理   │
│ · evidence_engine 五桶证据/统一图谱/失效检测 │   │ + LLMCallOperator + 4项 A/B 回归门禁   │
│ · deep_quality_engine 因果/统计/复现审查    │   │ + tool_registry (16工具) + Kahn 环检测 │
│ · v7_model_eval 三大冻结集 + 6态诚实在线框架 │   │ + agent_orchestrator_v6 动态重规划/HITL│
└──────────────────────┬──────────────────────┘   └────────────────┬───────────────────────┘
                       └───────────────────────┬───────────────────┘
                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│  WorkSwarm 双轨协同蜂群（隔离环境 .workswarm-venv · SwarmFlow Engine）                     │
│  Phase 1 map_parallel(5规则) → Phase 2 parallel+agent(4角色盲审, 4厂商异构路由)           │
│  → Phase 3 逐字证据闸门(隔离 span_unbound) → Phase 4 verify(一票否决反事实矩阵)            │
│  → Phase 5 human() WAL 暂停/0重复恢复 + BudgetLedger 令牌熔断 → Phase 6 定向复核           │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

## 3. V7 核心子系统架构详述

### 3.1 Multimodal Scientific Figure Intelligence（`prototype/multimodal_figure_engine.py`）
- 统一提取 PDF 嵌入图、DOCX 图像、LaTeX ZIP 归档图表（如 QASPER `qasper_learning_curve.png` / `qasper-fig1.pdf`）及独立 PNG/JPEG/TIFF/SVG 图像，计算 SHA-256 资产指纹并识别图表类型、坐标轴/单位、图例、多子图与误差棒。
- 支持矢量 SVG 与光栅图坐标映射及误差带复算，**严格区分**原始实验数据、图像像素估算值、模型推断与人工确认四类来源；在无 Pillow/numpy 的精简便携运行时自动优雅降级为纯标准库 SVG 矢量解析与 PNG 头尺寸探测；无法可靠识别时强制输出 `图表结构无法可靠识别，需要人工检查。` 并接入统一多模态证据图谱。

### 3.2 Cross-Paper Evidence Intelligence（`prototype/cross_paper_evidence.py`）
- 对论文引文论断执行 5 级访问权限分层（`metadata_only` / `abstract_only` / `open_fulltext` / `user_authorized_fulltext` / `restricted_paywalled`）与 5 级支持判定（`directly_supported` / `partially_supported` / `contextually_supported` / `contradicted` / `unverifiable`），禁止将仅有摘要或受限文献标记为全文验证。
- 内置研究条件/样本/终点/适用范围匹配器、多篇文献冲突保留器、同团队/同数据集非独立证据去重器、抗 SSRF 白名单域名守卫与 SQLite WAL SHA-256 本地缓存。

### 3.3 16 工具能力注册中心与动态重规划编排器（`tool_registry.py` + `v7_planner_tools.py` + `agent_orchestrator_v6.py`）
- 在 V6 12 工具基础上增量注册 4 项通用能力（`claim_strength_audit`、`rebuttal_verification`、`multimodal_figure_audit`、`cross_paper_verification`，共 **16 项声明式工具**），通过 Kahn 算法拦截 DAG 环与缺失依赖；支持任务上下文透传修订稿与回复信，在运行中基于真实中间发现动态重规划并记录 `replan_history`，将敏感操作强制阻断于 `awaiting_human` 等待作者审批（HITL），故障恢复跳过全部已完成幂等步骤（`WAL 5/5 = 100%`）。

### 3.4 深层科研质量审查与项目级科研知识空间（`deep_quality_engine.py` + `project_knowledge_space.py`）
- `deep_quality_engine.py` 执行 6 类结论强度/因果外推识别（`auto_rewrite_applied=False`）、4 类统计可验证边界分级（区分可确定性复算 SE/CI/p 值与一致性检查）、8 维复现性缺口及 9 项投稿包结构检查。
- `project_knowledge_space.py` 在 `projects.sqlite3` 增量建立 `project_knowledge_assets` 与 `project_research_memory`，所有读写删操作强校验 `project_id` 归属（跨项目删改返回 `404`），并对 `confirmed_fact` 强制实施 **HTTP 403 作者独占写入门禁**。

### 3.5 防闪烁原生桌面、首启优化与统一发行架构（`desktop_*.py` + `ecosystem_telemetry.py` + `build_desktop_release.py`）
- 延续 V6 桌面防闪烁根治方案（工具栏原地更新 `ttk` 样式、WebView2 宿主 `WS_CLIPCHILDREN | WS_CLIPSIBLINGS`、`atomic_redraw` 跳过 `RDW_ERASE`）。
- V7 洁净环境实测定位并修复 `ecosystem_telemetry.py` 顶层急切导入 `openjiuwen` 导致新机首启 `POST /api/load-fixture` 耗时 >30s 的瓶颈，改为按需延迟导入降至 **<1s**；并在 `build_desktop_release.py` 中统一打入 `ecosystem/` 与带 `source_tree_sha256` / `launcher_sha256` 的 `release-manifest.json`，保证便携版、免安装 ZIP 与 NSIS 安装程序严格同源。

## 4. 全量核心 HTTP API 与多端接口总览

| 接口层 | 端点 / 方法 | 核心职责 |
| --- | --- | --- |
| **V7 多模态、跨文献与深度质量 REST** | `POST /api/v7/figures/analyze`、`POST /api/v7/cross-paper/verify`、`POST /api/v7/deep-quality` | 多模态图表解析与 Figure-to-Claim 核验、5 级跨论文全文验证与去重、深度科研质量审查 |
| **V7 项目科研知识空间 REST** | `GET /api/v7/project-space`、`POST /api/v7/project-space/assets`、`POST /api/v7/project-space/cross-check`、`POST/DELETE /api/v7/project-space/memory` | 严格 `project_id` 隔离的项目知识资产、跨稿件差异冲突检测与硬性 403 作者独占记忆门禁 |
| **V7 工具、Benchmark 与安全合规 REST** | `GET /api/v7/tools`、`GET /api/v7/security/audit`、`GET /api/v7/benchmark/suite`、`POST /api/v7/benchmark/run` | 16 工具能力注册表、12 项 V7 安全不变量实时自检、三大冻结集 + 6 态诚实多模型评测执行 |
| **V6 证据智能、动态编排与投稿模板 REST** | `/api/v6/evidence-intelligence`、`/api/v6/evidence-invalidation`、`/api/v6/agent/runs*`、`/api/v6/benchmark/*`、`/api/v6/project-*`、`/api/v6/annotations`、`/api/v6/venue-*`、`/api/v6/security-audit`、`/api/v6/prompt-injection-scan` | 完整兼容保留 V6 五桶证据、8 类失效检测、动态重规划/HITL、15 案例历史、多项目时间线/批注与刊物模板 |
| **V1–V5 全量兼容 REST** | `/api/import`、`/api/review`、`/api/recheck-changes`、`/api/projects*`、`/api/submission-readiness`、`/api/consistency-network`、`/api/agent/investigate`、`/api/agentic-workflow/*`、`/api/experience*`、`/api/evolution/ab-evaluate`、`/api/sandbox-patch-recheck`、`/api/swarm-debate-matrix`、`/api/sessions/compare`、`/api/rebuttal-draft`、`/api/ecosystem-telemetry`、`/api/rail-sandbox`、`/api/connector-sandbox` | 完整兼容保留 V1–V5 确定性核查、沙盒试修、回复信、蜂群、A/B 门禁与生态沙盒主链路 |
| **桌面原生桥 · CLI · FastMCP** | `webview2_host.dll` + `prototype/cli.py`（新增 `v7-figures` / `v7-cross-paper` / `v7-deep-quality` / `v7-security`）+ `prototype/mcp_service.py`（6 核心确定性 MCP 工具） | Windows 0ms 防闪烁内嵌工作室、终端流水线与零密钥离线 stdio MCP 服务 |

## 5. 边界与安全约束

- 仅监听本机回环 `127.0.0.1`；外部论文、PDF、图表、SVG 与被引文献均视为不可信数据，执行恶意 SVG/XXE/像素上限/解压炸弹/SSRF 白名单/双语 Prompt Injection 防护；密钥仅经 Windows DPAPI 或本地环境变量读取，绝不入仓、不落盘日志、不进发行包。
- 隐私外传门禁 `allow_external_transmission=False` 默认开启，未获作者显式授权严禁向任何第三方大模型发送论文内容；不支持扫描 PDF OCR、复杂图像原始数据替代或自动学术评审裁决。
