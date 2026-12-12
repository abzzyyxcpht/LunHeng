# 论衡（LunHeng）系统架构设计

## 1. 架构设计目标

科研论文投稿前自查面对两类互相矛盾的挑战：**纯规则程序无法理解自然语言语境限定**（例如 CASIMIR 论文同一句中的 `large test` 与 `small test`），而**纯大模型审稿存在引文幻觉、数值算错、多数决抹平反证以及越权拍板风险**。

论衡提出**双轨可信智能体架构（Dual-Track Trustworthy Agent Architecture）**：
- **轨道 A（确定性事实内核）**：按规则复算数据划分、混淆矩阵、正文/表格数值区间与来源文件哈希，产生独立于模型意见的规则工单基线；
- **轨道 B（openJiuwen 自主推理与双轨蜂群）**：以原生 `ReActAgentEvolve`、`VerbatimEvidenceRail`、`WorkSwarm SwarmFlow` 与 `LLMCallOperator` 承担深度工具调查、多角色盲审、逐字补丁生成与人机共治自演进，**模型意见仅作证据化参考，绝不自动关闭确定性工单**。

## 2. 总体系统架构

```text
┌────────────────────────────────────────────────────────────────────────────┐
│  Flagship Studio v2 交互层（瓷墨/曜石双主题 · Windows 桌面 · CLI · MCP）   │
│  [一键实稿+智能阅读] [ReAct 抽屉] [Swarm SVG拓扑] [雷达/图谱] [护栏攻防沙盒] │
└─────────────────────────────────┬──────────────────────────────────────────┘
                                  │ Loopback HTTP / Desktop IPC / FastMCP
┌─────────────────────────────────▼──────────────────────────────────────────┐
│  材料导入与来源映射层（ingest / latex_project / tables / computed_facts）    │
│  Word · 单/多文件 LaTeX ZIP（安全内存展开）· Markdown · 文字 PDF · 实验 CSV │
│  → 统一 Document 快照 + 文件 SHA-256 + 源码行号/表格单元格坐标 + 只读事实表   │
└───────────────────┬────────────────────────────────────┬───────────────────┘
                    │ 轨道 A：确定性权威基线              │ 轨道 B：openJiuwen 智能体引擎
┌───────────────────▼────────────────────┐  ┌────────────▼───────────────────┐
│ openJiuwen Core Workflow 并行图        │  │ openJiuwen ReActAgentEvolve    │
│ (Workflow / WorkflowComponent)         │  │ + 6 个原生 LocalFunction 工具   │
│ 5 类确定性规则专家：                   │  │ + VerbatimEvidenceRail 护栏    │
│ · data（数据划分）· statistics（复算）  │  │ + ContextEngine 预算治理       │
│ · scope（范围）   · references（引文）  │  │ + LLMCallOperator 提示词演进   │
│ · ledger（数值一致性账本）              │  └────────────┬───────────────────┘
└───────────────────┬────────────────────┘               │
                    └─────────────────┬──────────────────┘
                                      ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  WorkSwarm 双轨协同蜂群（隔离环境 .workswarm-venv · SwarmFlow Engine）       │
│  Phase 1 map_parallel(5规则) → Phase 2 parallel+agent(4角色盲审, JSONSchema)│
│  → Phase 3 逐字证据闸门(隔离 span_unbound) → Phase 4 verify(一票否决留分歧)  │
│  → Phase 5 human() WAL 暂停/恢复 + BudgetLedger 令牌熔断 → Phase 6 定向复核 │
└─────────────────────────────────┬──────────────────────────────────────────┘
                                  │
┌─────────────────────────────────▼──────────────────────────────────────────┐
│  本地安全与持久化层（零密钥入仓）                                            │
│  · openjiuwen.core.foundation.llm 多协议桥（ModelArts/DeepSeek/Qwen/MiniMax）│
│  · Windows DPAPI 密钥保险箱（%LOCALAPPDATA%\LunHeng\api.key）               │
│  · SQLite WAL（会话历史 + 可审签经验库 + 演进提案）· SHA-256 审计链与报告     │
└────────────────────────────────────────────────────────────────────────────┘
```

## 3. 多文件源稿解析与安全防线

- `latex_project.py` 与 `latex_import.py` 仅在内存中安全解析 `.zip` 中的 `\input`、`\include`、`\subfile` 引用图，**绝不调用 TeX 编译器或执行宏命令**。
- 将展开后的段落字符区间精确映射回 `source_path`、文件 SHA-256、起止行号及表格 `source_cells` 网格坐标。
- 对路径穿越、符号链接、加密 ZIP、循环引用、缺失引用、ZIP 炸弹压缩比及超限字节均执行原子拒绝，失败导入绝不破坏当前工作区。

## 4. 双轨 Agent 编排与执行机制

### 4.1 自主证据调查员（`prototype/jiuwen_investigator.py`）
- 基于 `ReActAgentEvolve`、`ReActAgentConfig` 和 `ContextEngineConfig` 注册 6 个 `LocalFunction`：`inspect_manuscript_span`、`compute_verified_facts`、`run_deterministic_check`、`search_counterevidence`（局部段落关键词匹配排序）、`query_audit_experience`、`propose_verbatim_patch`。
- 调查默认使用本机模式。作者明确同意后才可向所选服务发送本次问题、检索证据及调查所用经验。更换服务地址要重新核对凭据目的地。工作区切换后，前一稿件的迟到响应不会填入新稿件。

### 4.2 框架级护栏 `VerbatimEvidenceRail`（`prototype/jiuwen_rails.py`）
- 直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，通过 `await agent.register_rail(rail)` 挂载：
  - `before_tool_call`：强制工具白名单与最大调用步数（`max_tool_calls=8`）熔断；
  - `after_tool_call`：脱敏潜在密钥回显并记录毫秒级执行轨迹；
  - `after_model_call` 记录该轮规划、耗时及服务返回的 token 用量。
  - `after_invoke` 检查最终输出中预设的越权措辞并记录告警。在组装调查结果时，`audit_citations()` 将各候选引文与指定段落逐字比对，未匹配项进入 `rejected_citations`。上下文用量在模型调用前读取。

### 4.3 WorkSwarm 双轨协同蜂群（`prototype/swarmflow/lunheng_agentic_swarm_flow.py`）
- 运行于独立隔离解释器 `.workswarm-venv`（`workswarm 0.2.7` + `openjiuwen 0.1.19`），通过 JSON IPC 子进程隔离依赖与凭据：
  1. `map_parallel` 并行执行 5 类确定性基线；
  2. `parallel` + `agent(schema=BLIND_SCHEMA)` 并行调度 4 位语义专家盲审（彼此隔离防锚定）；
  3. 逐字证据闸门隔离未绑定原文的 `span_unbound` 候选项；
  4. 对通过逐字闸门的前 3 个候选，`verify()` 最多调度两个其他角色交叉质询。`fail` 票生成分歧记录，供作者查看论据。
  5. `human(label='author_revision')` 触发真实 `WorkflowAborted(reason='pause')` 并落盘 `journal.json` / `journal.json.wal`，作者补证恢复后原生从日志重放已完成盲审与投票（0 重复模型调用），并仅对受材料变化影响的确定性规则执行定向复核；
  6. `BudgetLedger` 按返回用量更新账本。质询前检查剩余预算，触及上限的候选保留为待核实。并发请求已发生的用量仍需按模型服务账单核对。

## 5. 上下文、可审签经验记忆与自演进机制

- `prototype/audit_experience.py` 以 SQLite WAL 持久化维护 `experiences` 与 `evolution_proposals` 表，允许作者一键将工单误报限定词（如 `large test` vs `small test`）或领域核查口径沉淀为结构化经验。
- 本机从经验和已记录的调查统计生成待审提案。单条提案批准后，`LLMCallOperator.set_parameter("system_prompt", ...)` 在同一数据目录的后续调查中加入其指引，撤回后停止注入。已保存的经验也可单独由工具检索。界面的演进版本值统计当前已批准提案数。

## 6. 多协议安全模型桥与可观测性

- 调查员与探活使用 `prototype/llm_bridge.py` 的 openJiuwen 客户端配置，支持 OpenAI 兼容与 Anthropic 协议。ModelArts、DeepSeek、DashScope 和 MiniMax 各有预设；历史联网回执对应 OpenCode Zen 网关。隔离 WorkSwarm 子进程由 `swarm_agentic_worker.py` 按所选协议发送请求。
- 模型桥将 `max_retries` 设为 0，校验服务地址并默认要求 HTTPS。显式配置时可使用本机回环 HTTP。公开默认配置在 `config/model.json`，本地覆盖在所选数据目录。密钥另从 Windows DPAPI 或环境变量读取。

## 7. 质量视图与证据图谱架构

- `insights.py` 与 `dossier.py` 仅从当前冻结审查快照和本地会话数据库只读计算带分子/分母与文字口径的质量指标，前端 `insight.js` 以 **SVG 环形仪表盘 + 五维确定性核查轮廓雷达图** 可视化呈现（不生成伪论文综合评分）。
- `graph.js` 严格按真实 `anchors` 构建「工单 → 稿件位置 → 来源文件」三层关系图，新增缩放工具栏与 2 跳悬停路径聚焦高亮，点击节点直达原稿段落并触发聚光灯脉冲动画。
- `ecosystem_telemetry.py` + `ecosystem_hub.js` 提供 **openJiuwen 生态与护栏攻防中心**，实时展示 7/7 核心 SDK 运行态、4 类跨领域 Agentic Hub 资产与 2 组上游开源 PR，并开放零费用、零 API 密钥的 `POST /api/rail-sandbox` 实时探针，支持评委在浏览器内交互测试 `VerbatimEvidenceRail` 的工具白名单阻断、逐字引文拦截（`span_unbound`）与权限边界告警。

## 8. 边界与安全约束

- 仅绑定本机回环地址（Docker 容器内显式 `--host 0.0.0.0` 并由 Compose 映射至宿主机 `127.0.0.1:8770`）；
- 不支持扫描 PDF OCR、复杂统计模型重训或科学创新性裁决；SHA-256 链式事件证明包内一致性与可重放性，不替代第三方司法存证或可信时间戳。
