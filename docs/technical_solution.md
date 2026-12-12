# 论衡（LunHeng）核心技术方案

## 1. 场景痛点与方案创新

科研作者在反复修改论文稿件与实验表格时，常出现摘要/正文与表格数值脱节、训练/测试划分交叉、结论过度外推、或审稿意见无法精确定位等问题。传统文本检索无法理解“同一方法、同一指标、同一划分”的结构约束；而直接把整篇论文交给通用大模型评审，又会面临三大致命缺陷：
1. **数值与引文幻觉**：模型容易编造原文不存在的句子或算错准确率分母；
2. **多智能体群聊从众**：常见多数决辩论会抹平少数但关键的反证意见；
3. **黑盒不可复现**：无明确授权与预算控制，重启后丢失进度，也无法把团队积累的领域口径安全沉淀为可控演进。

论衡围绕上述痛点，设计并实现了**“确定性事实基线 + openJiuwen ReAct 自主调查 + VerbatimEvidenceRail 逐字护栏 + WorkSwarm 一票否决双轨蜂群 + 人机共治自演进”**完整技术方案。

## 2. 核心技术模块实现

### 2.1 多格式安全导入与精确坐标映射
- 支持 `.docx`、`.tex`、多文件 LaTeX `.zip`、`.md`、文字 `.pdf`、实验 `.csv` 及结构化 `.json`。
- `latex_project.py` 在纯内存中解析多文件引用图，计算文件 SHA-256 哈希，并将展开后的文本与表格精确回溯到源文件、起止行号及表格单元格坐标（`source_cells`）。
- 严格拦截路径穿越、符号链接、加密包、循环引用与异常压缩比；失败时保持原工作区原子不变。

### 2.2 轨道 A：五类确定性核查内核与只读事实表
- 涵盖**数据完整性**（训练/测试 ID 交集、重复编号）、**统计复算**（基于逐行记录以有理数精确对比报告准确率）、**主张边界**（外推声明与站点覆盖）、**引文证据**（DOI 格式与可选 Crossref 元数据核验）及**数值一致性账本**（比对同一指标、同一划分的打印精度区间与算术约束）。
- `computed_facts.py` 生成带 `facts_hash` 的只读事实表，后续任意模型或 Agent 仅可引用，不得篡改。

### 2.3 轨道 B：openJiuwen `ReActAgentEvolve` 自主调查员与 `VerbatimEvidenceRail`
- `prototype/jiuwen_investigator.py` 实例化原生 `openjiuwen.core.single_agent.ReActAgentEvolve`，通过 `ability_manager.add_ability` 装配 6 个 `LocalFunction` 工具：
  1. `inspect_manuscript_span`（按段落 ID 及上下文窗口精读原文与行号）
  2. `compute_verified_facts`（触发只读事实复算）
  3. `run_deterministic_check`（定向调用指定确定性规则角色）
  4. `search_counterevidence`（在当前导入的稿件段落中，按查询词重合度和段落长度排序，返回候选反证上下文）
  5. `query_audit_experience`（检索本机已沉淀的可审签经验库）
  6. `propose_verbatim_patch`（强制先过逐字校验再签发可复制 Diff 修订补丁）
- `prototype/jiuwen_rails.py` 实现原生 `AgentRail` 回调。工具入口检查白名单与调用次数，运行结束后按指定段落核对候选引文，将未绑定项单列。对越权措辞的模式检测会生成告警。模型只能提出候选、逐字引文或补丁建议。

### 2.4 双轨 WorkSwarm 协同蜂群（一票否决与 WAL 持久化恢复）
- `prototype/swarmflow/lunheng_agentic_swarm_flow.py` 与 `prototype/swarm_agentic_worker.py` 在隔离的 `.workswarm-venv` 中驱动原生 `openjiuwen.agent_teams.workflow.engine.runner.run_workflow`：
  - **Phase 1 (`map_parallel`)**：并行运行 5 类确定性规则；
  - **Phase 2（`parallel` + `agent(schema=BLIND_SCHEMA)`）**：4 个角色分别生成初评，联网时共用一个模型端点，离线样例使用角色夹具。
  - **Phase 3（逐字证据闸门）**：对候选的段落编号和引文执行逐字匹配，未匹配项记录为 `span_unbound`。匹配成功仅说明该引文可定位。
  - **Phase 4（`verify`）**：对通过闸门的前 3 个候选安排交叉质询。每项最多由两个其他角色复核，保留 `fail` 票的理由与分歧；预算不足时保留待人工核对状态。
  - **Phase 5（`human()` WAL 暂停与恢复）**：写入 `journal.json` 与 `journal.json.wal`。作者可提交说明及修订材料后恢复任务，复用此前的盲审与质询结果。`BudgetLedger` 按模型返回的用量记账，并依据剩余预算决定是否继续质询。
  - **Phase 6 (定向复核)**：仅对受修订影响的确定性规则重新计算并签发新版本审计链。

### 2.5 可审签经验记忆与 `LLMCallOperator` 自演进
- `prototype/audit_experience.py` 管理同一本地数据目录内共享的经验库。作者保存的经验可供调查工具检索。提示词提案默认待审，批准后才由 `LLMCallOperator` 应用于后续调查，撤回后停止注入该提案。已有稿件的规则工单不受影响。当前演进版本指标是已批准提案的数量。

### 2.6 Flagship Modern Studio 交互与前端架构
- 设计系统提供 Porcelain Ink（浅色）、Obsidian Atelier（深色）与跟随系统主题、WCAG AA ≥ 4.5:1 对比度、可见键盘焦点及阅读字号设置；浏览器验收覆盖 1440 / 1280 / 390 / 320px 视口零横向溢出与零标题遮挡。
- 构建完整的 Flagship Studio v2 交互创新矩阵：
  - **一键实稿快启与智能原稿阅读器**（`studio_innovations.js` + `POST /api/load-fixture`）：首屏 1 键载入 QASPER 实稿冲突/修复副本、CASIMIR 原稿或合成 CSV 并立即运行本机核查；支持交互式五角色筛选计数条、「仅看涉证段落」过滤、段落内双向工单/AI 调查徽章及一键导出行内证据批注稿（`.md`）；
  - **悬浮 ReAct 自主调查抽屉**（`investigator.js`）：工具轨迹、护栏徽章、ContextEngine 预算条、逐字 Diff 补丁卡与一键沉淀经验；
  - **WorkSwarm 双轨动态 SVG 拓扑画布**（`swarm_arena.js`）：随任务状态实时点亮的 SVG 拓扑流图、逐字闸门漏斗与 `span_unbound` 隔离抽屉、一票否决分歧对照卡、BudgetLedger 预算条与 WAL 零重复恢复；
  - **五维确定性核查雷达 + 可缩放 2 跳聚焦证据图谱**（`insight.js` / `graph.js`）；
  - **openJiuwen 生态与护栏攻防中心**（`ecosystem_telemetry.py` / `ecosystem_hub.js`）：7 项 SDK 运行态 + 4 类 Hub 资产 + 2 组上游 PR + 零密钥实时 `VerbatimEvidenceRail` 攻防沙盒（`POST /api/rail-sandbox`）。

## 3. 真实开放许可语料评测与历史联网端到端实测

### 3.1 8 篇开放许可真实多文件论文语料（确定性基线）
评测集包含 8 篇固定 arXiv 版本开放许可论文（开发组：QASPER、ARIES、PaperQA2、MARG；冻结组：SciFact、CASIMIR、ReviewCritique、NLPeer），每篇包含未修改原版、明确标注的合成 AuditProbe 缺陷版与修复版：
- 开发组（v2 协议，独立 600,000 字符预算）：导入、定位、探针检出、修复关闭与重复运行一致性全部 **4/4**，单元格来源覆盖率 **99.68%**；
- 冻结组的 4 篇稿件按 v1 协议保留原测量结果，导入、定位、合成探针检出及修复等工程检查均为 4/4，模型调用 0 次。开发组和冻结组使用不同评测协议；这些结果不能推算自然论文错误的召回率。
- **CASIMIR 真实边界案例透明披露**：冻结组 CASIMIR 原稿中，规则检出 `3,733` 与 `1,062` 样本量冲突；人工复核确认原文同一句以 `large test` / `small test` 区分两个子集，属于确定性规则遗漏规模修饰导致的疑似误报。该案例既作为规则边界完整保留，又成为轨道 B 自主调查员的真实挑战验证用例。

### 3.2 本地留存的 `deepseek-v4.1-flash` 历史联网运行
发行源码中的 `demo/evidence/subproject_a/live_deepseek_e2e.json` 汇总一次经 OpenCode Zen 网关、OpenAI 兼容协议调用 `deepseek-v4.1-flash` 的记录。下表保留当次返回的计数。本版浏览器回归单独验证本机调查和离线蜂群。

| 实测阶段 | 实际调用的 openJiuwen 核心组件 | 实测关键结果 |
| --- | --- | --- |
| 1. 模型探活 | `openjiuwen.core.foundation.llm.Model` + OpenAI 兼容客户端 | 该次连通成功，2957 ms，输入 44 / 输出 17 tokens。 |
| 2. CASIMIR 原稿自主调查 | `ReActAgentEvolve`、6 个 `LocalFunction`、`VerbatimEvidenceRail`、`LLMCallOperator` | 共 7 次工具调用、24 个轨迹步骤。模型指出 `large test (3,733)` 与 `small test (1,062)` 是不同子集；4/4 条候选引文匹配，0 条越权告警，1 条补丁的目标引文校验通过。 |
| 3. 双轨 WorkSwarm 蜂群 | `map_parallel`、`parallel/agent`、逐字闸门、`verify`、`human` WAL、`BudgetLedger` | 4 个角色产生 20 个候选，引文绑定 20/20，其中 3 项进入质询；该次记录分歧数为 0。账本记录 23,959 / 24,000 tokens，任务从 `awaiting_author` 恢复到 `completed`，保留 2 个版本。 |

## 4. 工程验证与复现路径

| 验证对象 | 结果与依据 |
| --- | --- |
| 本版业务与发布工具 | 源码内提供后端与发布工具的 unittest 回归入口。 测试入口为 `demo/prototype/tests/` 和 `demo/tools/tests/`。 |
| 真实 Web 工作台 | 本机 Chrome 导入 CASIMIR 原稿，执行证据调查、明暗与窄屏检查、真实 WorkSwarm 引擎的离线角色夹具验证，以及等待作者、重开任务和切稿后的过期响应隔离。结果见发行源码 `demo/evidence/subproject_a/flagship_studio_validation.json`。 |
| Windows 成品 | 归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项。两套配置为自动化评委环境。 |
| 演示媒体 | 1920×1080，147.23 秒，H.264/AAC，完整解码通过。演示中的修订验证探针和离线角色样例有独立标注。 |
| 生态资产 | 四套资产分别提供自检脚本与运行记录，位于源码的 `demo/ecosystem/`、`demo/evidence/ecosystem/`。 |

## 5. 已知限制与后续演进方向

1. **当前边界**：不支持扫描 PDF OCR、通用复杂版面 PDF 表格解析、深度统计模型重训与科学创新性评审；模型同源多角色不等于独立人类专家，哈希链不替代外部司法存证。
2. **后续规划**：引入独立多语种/多学科真稿新评测集以持续迭代规模限定词规则；支持多厂商异构模型分别扮演不同盲审角色；完善跨平台打包及在线托管体验。
