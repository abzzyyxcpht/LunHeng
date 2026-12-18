# 《论衡 LunHeng》V8.0 Round 4 — 系统架构设计文档

## 1. 产品定位与设计哲学

**论衡 LunHeng** 是一款 **AI-native 科研完整性核查、多模态证据验证、动态专家反证与长期科研任务工作空间**（AI-native Scientific Research Integrity & Submission Readiness Workspace）。

系统坚持四项不可破坏的认识论与工程公理：
1. **确定性优先、模型受限**：核心数学一致性、统计口径校验、引文锚定与状态机由本机离线确定性引擎保证；任何大模型输出仅作**候选建议**，绝不自动覆盖确定性发现或替作者关闭工单/终结任务（HTTP 403 硬门禁）。
2. **逐字证据护栏 (`VerbatimEvidenceRail`)**：所有证据引用必须绑定原稿段落与字符坐标（支持 Unicode 连字与 PDF 跨行断词归一化），无原文支撑的输出一律隔离为 `span_unbound`。
3. **诚实不确定性与权限分离**：未访问原始实验数据（`raw_data_verified=false`）、不预测录用概率（`predicts_acceptance=false`）、绝不伪造隐藏思维链（`hidden_chain_of_thought_fabricated=false`）；外部 API 未配置或返回 HTTP 402 时诚实降级并记录 `actual_tokens=null`、`actual_cost_usd=null`。
4. **严格项目物理隔离与防篡改审计**：所有项目数据、记忆、工单、长期任务、经验规则均按 `project_id` 隔离，审计日志采用 SQLite WAL + SHA-256 哈希链 + `BEFORE UPDATE / BEFORE DELETE` 防篡改触发器。

---

## 2. 总体分层架构

```mermaid
flowchart TB
    subgraph Client["客户端与交互层（冷调中性极简 UI · 零闪烁持久化外壳）"]
        Web["研究工作空间 V3（6 标签页）\n阅读器 V3 · 工单 V2 · 动态专家 · 质量驾驶舱 · Agent 轨迹 · 长期任务中心"]
        Desktop["Windows 原生桌面客户端\nMinGW 论衡.exe + Embedded CPython 3.13.9 + Tk + WebView"]
        CLI["统一 CLI (`prototype.cli`)\nv8-tasks · v8-model-eval · v8-benchmark-v4 · v8-demo-12act"]
        MCP["FastMCP / Native MCP 工具服务"]
    end

    subgraph Bridge["接口与安全门禁层"]
        HTTP["本机回环 HTTP 服务 (`server.py`)\n仅监听 127.0.0.1 · 大小限制 · 403 权限门禁"]
        V8Bridge["统一桥接层 (`v8_api_bridge.py`)\nRound 1~4 全能力统一编排"]
    end

    subgraph Engines["V8 核心科研智能引擎（EA-01~EA-12 全修复）"]
        Quality["深层科研质量引擎 V2 (`scientific_quality_v2.py` + `deep_quality_engine.py`)\n5 学科版本化规则包 · A/B/C 统计分级 · 6 级主张强度"]
        Experts["动态专家路由与 5 阶段独立反证 (`expert_collaboration_v2.py`)\n7 类专家 · Kahn DAG · 反伪独立性 · 非多数投票裁决"]
        Figures["多模态科研图表引擎 V2 (`multimodal_figure_v2.py`)\n11 类图表 · 5 级溯源 · 100x 比例/百分比归一化"]
        CrossPaper["跨论文证据网络 V2 (`cross_paper_network_v2.py`)\n8 层实体图谱 · 6 类非朴素冲突归因 · 7 信号独立性"]
        OpenData["开放科研数据适配与溯源 (`open_research_adapter.py`)"]
    end

    subgraph HyperAgent["Round 4 长期数字主体层（对齐 openJiuwen HyperAgent / AgentOS）"]
        TaskCenter["长期任务中心 (`long_task_center_v4.py`)\n9 态严格 FSM · SQLite WAL 步骤级断点 · 零重复恢复"]
        Followups["状态驱动主动跟进引擎\n仅源于持久化 DB 状态 · 0 虚假后台任务"]
        Governance["受治理经验沉淀与回滚\nproject_id 隔离 · external_training=false · 作者回滚"]
        ModelRes["异构模型韧性网关 V4 (`model_resilience_v4.py`)\n6 供应商契约 · 10 类故障降级 · DPAPI 密钥隔离"]
    end

    subgraph Storage["分离式持久化存储（程序目录 0 写入）"]
        WAL["SQLite WAL 数据库簇\n`v8_long_tasks.sqlite3` · `v8_workspace_v2.sqlite3` · `v8_quality_rules.sqlite3` · `v8_expert_runs.sqlite3`"]
        OpenJiuwen["openJiuwen 生态层\n`agent-core` (`openjiuwen==0.1.19.post2`) · `WorkSwarm` · 7 份 Agentic Hub 资产 · `ToolBudgetAuditRail`"]
    end

    Web --> HTTP
    Desktop --> HTTP
    CLI --> V8Bridge
    MCP --> V8Bridge
    HTTP --> V8Bridge
    V8Bridge --> Engines
    V8Bridge --> HyperAgent
    TaskCenter --> Engines
    TaskCenter --> WAL
    Followups --> WAL
    Governance --> WAL
    ModelRes --> OpenJiuwen
    Engines --> OpenJiuwen
```

---

## 3. Round 4 核心架构增量详解

### 3.1 长期科研任务中心 (`long_task_center_v4.py`)
将 openJiuwen HyperAgent / AgentOS 的“长期运行、持续跟进、经验沉淀”理念工程化落地，而非停留在单轮问答：
- **严格 9 态生命周期 (`TASK_STATES_V4`)**：`pending` → `planning` → `running` → `awaiting_human` → `completed`，并完整支持 `paused`、`recoverable`、`failed`、`cancelled` 与显式转换矩阵 `ALLOWED_TASK_TRANSITIONS_V4`。
- **5 步 Kahn 无环 DAG 检查点**：`step_1_quality_v2` → `step_2_expert_collab_v2` → `step_3_ticket_sync_v2` → `step_4_readiness_and_trace_v3` → `step_5_human_confirmation_gate`，每步持久化至 `task_step_checkpoints_v4 (UNIQUE(task_id, step_id))`，中断后 `resume_task()` 直接复用既有检查点，保证 **`duplicate_executions == 0`**。
- **作者终审硬门禁 (`TaskAuthorityError`, HTTP 403)**：`model` / `agent` / `system` 尝试确认完成任务或回滚经验/候选规则时，直接触发 HTTP 403 并记入 SHA-256 审计链。
- **纯状态驱动主动跟进 (`compute_proactive_followups_v4`)**：实时扫描未决高风险工单、可恢复/暂停长任务、待人工确认任务、未复核修订影响与决策记忆，绝不伪造后台定时提醒或未授权外发消息。
- **受治理经验沉淀 (`get_governed_experience_overview_v4`)**：统一呈现项目内决策记忆与候选规则，强制不变量 `external_training_allowed=false`、`cross_project_sharing_allowed=false`、`unapproved_in_production_count=0`，且支持作者可审计回滚。

### 3.2 异构模型韧性网关 V4 (`model_resilience_v4.py`)
- 统一 6 类供应商标签与双协议（OpenAI / Anthropic）配置校验、超时控制、有界重试、`Retry-After` 退避、错误分类、隐私授权门禁与 SHA-256 模型审计链。
- 严格区分五类执行来源（`live_online_call`、`local_offline_rules`、`cache_hit`、`controlled_fault_injection_test`、`historical_eval`）。

### 3.3 桌面端与 V7 永久隔离部署架构
- V8 Round 4 Windows 发行物拥有独立安装目录（`%LOCALAPPDATA%\Programs\LunHeng-V8`）、独立 HKCU 卸载注册表键（`LunHeng.Desktop.V8`）、独立快捷方式（`论衡工作台 V8`），与 V7.0.0（`LunHeng.Desktop`）物理隔离，零冲突共存。
- 程序目录保持只读洁净（0 个 `.sqlite3` 写入），所有用户数据库与审计日志落入独立用户数据目录，卸载时 100% 保留用户科研数据。
