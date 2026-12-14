# 论衡（LunHeng）核心技术方案（Flagship V6）

## 1. 场景痛点与从 V5 到 V6 的生产力跃迁

V5 已完成双轨核查、现代极简视觉、多项目工作空间、12 维就绪、静态任务规划 DAG 与一致性网络。V6 聚焦从“功能完整”走向**真实科研生产力**，直击五大深层痛点：
1. **证据粒度与跨版本失效**：如何区分直接证据/间接线索/反证/缺失/未验证，并在修订论文后第一时间发现哪些旧证据与审稿回复已经失效；
2. **Agent 自治与安全可控平衡**：如何让 Agent 基于工具能力声明在运行中动态重规划，同时以硬预算与人工检查点（HITL）守住科研确认权底线；
3. **可复现科研质量证明**：如何用覆盖 15 类科研故障模式的冻结评测集与透明指标公式定量证明架构演进增益，而非仅罗列测试数；
4. **项目隔离与可配置投稿决策**：如何保证多篇投稿项目零串扰、支持 Nature/ACL 参考模板与自定义模板的 5 态差距分析，并在阅读器内选中原文直接驱动核查与批注；
5. **桌面长期稳定性与安全纵深**：如何根治 Win32/WebView2 按钮闪烁、防御外部论文 Prompt Injection，并以 V6 最终集成版完成真实 ≥30 分钟长稳验证。

## 2. 核心技术实现（V6 旗舰升级）

### 2.1 轨道 A/B 双轨底座与 7 项 openJiuwen 核心能力
- 完整保护 V1–V5 成熟底座：多文件 LaTeX ZIP 纯内存展开与精确行号/单元格坐标、5 类确定性规则专家与 `facts_hash` 只读事实表、`ReActAgentEvolve` + 7 `LocalFunction`（含引文连接器工具）+ `ContextEngineConfig(24)` + 原生继承 `AgentRail` 的 `VerbatimEvidenceRail`、`WorkSwarm SwarmFlow` 一票否决反事实矩阵与 4 厂商异构路由、`LLMCallOperator` + 4 项离线 A/B 回归门禁、原稿内存沙盒试修 `.patch`、逐点审稿回复信工坊与跨版本 SHA-256 对比。

### 2.2 V6 Evidence Intelligence Engine 与 8 类跨版本证据失效（`evidence_engine.py`）
- **五类证据桶与 7 要素可信度**：基于 `consistency_network` 对每条主张构建 `direct_evidence` / `indirect_evidence` / `contradictory_evidence` / `missing_evidence` / `unverified_evidence` 五桶，配合 7 项可解释核验要素（是否具逐字原文依据、是否通过确定性规则、来源可靠性、上下文偏差提醒、是否存在反证、引文异常检出、是否需作者确认），明确遵守“未检出不等于通过、无反证不等于证据充分”，证据不足时输出 **`证据不足，暂不能确认`**。
- **12 类节点交互图谱与 8 类失效检测**：覆盖 `claim / evidence / counter_evidence / citation / figure / table / method / result / conclusion / issue / revision / reviewer_comment`；`detect_evidence_invalidation` 确定性识别 `claim_deleted`、`scope_changed`、`value_changed`、`table_or_figure_changed`、`citation_replaced`、`section_moved`、`locator_broken`、`rebuttal_stale` 并给出前后原文坐标与一键定向复核负载。

### 2.3 V6 声明式 12 工具能力注册表与动态重规划编排器（`tool_registry.py` + `agent_orchestrator_v6.py`）
- 统一声明 12 项真实工具的 JSON Schema、前置条件、副作用、超时、幂等性、并行安全、重试策略与权限级；以 Kahn 算法实时拦截 DAG 循环与缺失依赖。
- **运行中动态重规划**：执行器在每步结束后检查真实产物——例如在 QASPER 实稿中 `deterministic_audit` 检出确认高风险冲突后，自动向 DAG 增补 `evidence_intelligence` 与 `human_confirmation_gate` 节点并写入 `replan_history`。
- **HITL 审批 + 硬预算 + 0 重复恢复**：敏感动作暂停于 `awaiting_human`；支持 `max_tool_calls` / `max_wall_s` / `max_model_calls` / `max_retries` 硬限制（区分 `预估值` 与真实度量，离线模式 `tokens_reported=None` 绝不伪造）；可控故障恢复跳过全部已完成幂等步骤（`skipped_already_completed_count > 0`）。

### 2.4 V6 多项目严格隔离、可配置投稿模板与阅读器 Pro Max（`project_timeline.py` + `venue_templates.py` + `v6_reader_max.js`）
- 所有时间线事件、段落批注、项目设置与自定义模板均以 `project_id` 强隔离存储于 SQLite WAL，自动化集成测试实证跨项目查询 0 泄漏、跨项目删除返回 `404`。
- 内置 `generic_preprint_v1`、`nature_portfolio_ref_v1`、`acl_arr_nlp_ref_v1`（显式声明 `source`、`version`、`updated_at` 与 `template_authority=reference_guide`）及项目级自定义模板，输出 5 态差距分析（`satisfied`/`unsatisfied`/`partially_satisfied`/`needs_verification`/`not_applicable`）与 4 阶段依赖行动计划（工作量显式标明`预估工作量（仅供参考，非实际耗时）`），支持一键交由 V6 Agent 执行。
- 阅读器 Pro Max 提供多关键词彩色高亮检索、阅读进度条、最近 6 跳历史、专注阅读模式、项目级段落批注与选中文本 5 快捷动作浮条。

### 2.5 桌面防闪烁根治、Prompt Injection 防御与 CycloneDX 1.5 SBOM（`desktop_*.py` + `security_audit.py` + `generate_v6_sbom.py`）
- 针对 Windows 原生桌面点击闪烁问题完成三层根因修复：工具栏原地切换 `ttk` 样式（零组件销毁）、WebView2 宿主启用 `WS_CLIPCHILDREN | WS_CLIPSIBLINGS` 与尺寸变更去重、`atomic_redraw` 在 WebView2 活跃态避免 `WM_SETREDRAW`/`RDW_ERASE`。
- `security_audit.py` 实现双语 5 类 Prompt Injection 扫描（指令覆盖、规则绕过、凭据窃取、工具提权、角色劫持）与原文不可变 `<untrusted_manuscript_data>` 包裹，在全部 12 篇内置真实开放论文（1,498 段）上实测 **0 误报**；`generate_v6_sbom.py` 导出 **179 依赖 CycloneDX 1.5 SBOM**（缺失元数据诚实标记 `UNKNOWN`，绝不臆测）与 6/6 安全不变量回执（1,884 文件 0 密钥泄露）。

## 3. 15 案例冻结科研 Benchmark 与四模式定量对照实验

数据源：[v6_frozen_cases.json](file:///e:/machinedeeplearning/HUAWEI云/openJiuwen智能体创新大赛/demo/evidence/benchmark/v6_frozen_cases.json)（`lunheng.frozen-bench.v6.0`，Apache-2.0 团队原创受控用例 + CC BY 4.0 真实 arXiv QASPER/CASIMIR 工程），在同一冻结 15 案例集、零外部模型调用（`$0.0000`）下实测 4 种模式（2 轮重复）：

| 执行模式 | 通过率 | Precision | Recall | F1 | Evidence Grounding | Citation Acc | FPR | FNR | Hallucination | Human Agree | WAL Recovery | Avg Latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`pure_rules_v5`**（纯规则基线） | 6/15 | 0.8333 | 0.3846 | 0.5263 | 0.8750 | 0.3333 | 0.5000 | 0.6154 | 0.6667 | 0.4000 | N/A | 16.53 ms |
| **`v5_consistency_stack`**（V5 一致性栈） | 10/15 | 0.9000 | 0.6923 | 0.7826 | 0.9091 | 0.3333 | 0.5000 | 0.3077 | 0.6667 | 0.6667 | N/A | 33.65 ms |
| **`v6_evidence_intel`**（V6 证据智能） | **15/15** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** | **0.0000** | **1.0000** | N/A | 36.92 ms |
| **`v6_agent_planner`**（V6 规划 Agent） | 12/15 | **1.0000** | 0.7692 | 0.8696 | 0.9091 | **1.0000** | **0.0000** | 0.2308 | **0.0000** | 0.8000 | **1.0000 (5/5)** | 154.10 ms |

- **坦诚对照结论**：
  1. 在 6 类结构化规则直检场景（`BENCH-01/02/03/07/11/15`），纯规则模式仅需 ~16.5ms 即与 V6 持平，适合低延迟快速初筛；
  2. `v6_evidence_intel` 在图表悬空引用、DOI/年份错误、逐字引文幻觉、CASIMIR 限定词消歧（FPR 从 50% 降至 0%）、复现性边界、无证主张与跨版本失效上实现决定性提升，延迟仅增至 36.9ms；
  3. `v6_agent_planner` 是唯一提供真实 5/5 (100%) SQLite WAL 断点 0 重复恢复能力的编排模式，但平均耗时约 154.1ms 且独立基础规划路径在 `BENCH-10/12/13` 仍有 3 项覆盖缺口，如实保留于对比看板供用户按场景选型；
  4. 本离线 Benchmark 均在 0 外部模型调用下测定，不代表联网真模型在开放跨学科自然长文上的泛化召回率（历史 `deepseek-v4.1-flash` 真机联网实测另完整留存于 `demo/evidence/subproject_a/live_deepseek_e2e.json`）。

## 4. 全链路工程验收与可复现证据链

| 验证维度 | 实测结果与可核验路径 |
| --- | --- |
| **后端、V6、桌面、CLI/MCP、安全与设计回归** | 源码内提供后端与发布工具的 unittest 回归入口。；V6 全量专项集成实测 **127 / 127 PASS**（证据智能 9、动态编排 11、冻结 Benchmark 5、项目隔离与模板 8、安全与注入 10、HTTP 全栈集成 4、桌面 3、CLI/MCP 32、设计系统 15 等） |
| **V6 多视口 Playwright 视觉与交互验收** | **26 / 26 PASS**，0 JS 错误、0 HTTP 错误，覆盖 `1920×1080` / `1440×900` / `1280×800` / `1024×768` / `390×844` 明暗双主题零水平溢出及全部 V6 新面板实机截屏（`demo/evidence/subproject_a/flagship_studio_validation.json`） |
| **V6 最终集成版 ≥30 分钟真实长稳实测** | V6 最终集成版实测连续运行 1811.7 秒（2026-12-14T12:56:24.006860+00:00 至 2026-12-14T13:26:35.733629+00:00），663 轮全链路循环（8998 次真实 API 请求），错误 0 项，预热后内存 238.79→210.14 MB（-28.65 MB），句柄 265→281，便携版启停探针全通过且 0 残留子进程（完整起止时间戳、逐分钟 RSS/句柄采样与便携版生命周期探针存于 `demo/evidence/soak/v6_30min_soak_final.json`） |
| **安全、Prompt Injection 与供应链 SBOM** | 6/6 安全不变量通过、12 篇真实论文 1,498 段 0 误报、1,884 文件 0 密钥泄露、CycloneDX 1.5 SBOM 收录 179 个真实依赖（`demo/evidence/security/sbom_v6.json` / `security_scan_v6.json`） |
| **6/6 Agentic Hub 资产洁净环境验真** | `verify_all_ecosystem_clean.py` 在独立临时沙箱逐包解压并实测全部 6 份 ZIP，**6/6 PASS、0 密钥泄露**（`demo/evidence/ecosystem/v5_clean_env_audit.json`） |
| **正式演示视频** | 1920×1080，149.05 秒，H.264/AAC，完整解码通过 |

## 5. 已知限制与后续演进方向

1. **当前实现边界**：不支持扫描 PDF OCR、复杂多栏 PDF 表格重排、深度统计模型重训、云端多用户并发协同或学术创新性评审；离线 15 案例冻结集覆盖核心故障模式，仍需在更多跨学科真实自然论文上扩展联网真模型对照实验。
2. **后续演进规划**：推进 `v6_agent_planner` 将 `BENCH-10/12/13` 能力自动纳入默认重规划策略；推进 6 类资产在 `agentichub.openjiuwen.com` 人工公开上架；持续跟进上游 PR `#3731` 合入进展并扩展跨平台桌面构建。
