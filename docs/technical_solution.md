# 论衡（LunHeng）核心技术方案

## 1. 场景痛点与方案创新

科研作者在反复修订论文手稿与实验表格时，常出现摘要/正文与表格数值脱节、训练/测试样本交叉、结论过度外推、引文元信息张冠李戴或审稿回复难以精确定位等问题。传统文本检索无法理解“同一方法、同一指标、同一划分”的结构约束；而直接把全文交给通用大模型评审，又面临三大痛点：
1. **数值与引文幻觉**：模型容易编造原文不存在的句子或算错混淆矩阵与准确率分母；
2. **多智能体群聊从众**：多数决投票会抹平少数但决定性的反证意见；
3. **黑盒不可复现**：缺少外发授权控制、预算上限与断点恢复机制，团队领域经验也无法可控沉淀。

论衡提出**“确定性事实基线 + openJiuwen ReAct 自主调查 + VerbatimEvidenceRail 逐字护栏 + WorkSwarm 一票否决双轨蜂群 + 人机共治自演进 + 桌面原生内置工作室”**一体化方案，将“可复算事实”与“可审计推理”彻底解耦又紧密协同。

## 2. 核心模块与关键技术实现

### 2.1 多格式安全导入与精确坐标映射
- 支持 `.docx`、`.tex`、多文件 LaTeX `.zip`、`.md`、文字 `.pdf`、实验 `.csv` 及结构化 `.json`。
- `latex_project.py` 纯内存展开多文件引用图，计算文件 SHA-256，并将正文段落与表格精确回溯到源文件、起止行号及表格单元格坐标（`source_cells`）。
- 严格拦截路径穿越、符号链接、加密包、循环引用与异常压缩比；失败导入保持当前工作区原子不变。

### 2.2 轨道 A：五类确定性核查内核与只读事实表
- 涵盖**数据完整性**（训练/测试 ID 交集、重复编号）、**统计复算**（基于逐行记录以有理数精确复算指标）、**主张边界**（外推声明与覆盖范围）、**引文证据**（DOI/arXiv 格式与 Crossref/arXiv 只读元信息核验，明确区分元信息核验与全文内容支持）及**数值一致性账本**（比对同指标、同划分的打印精度区间与算术约束）。
- `computed_facts.py` 生成带 `facts_hash` 的只读事实表，后续任意模型或 Agent 仅可引用，不得篡改。

### 2.3 轨道 B：openJiuwen `ReActAgentEvolve` 自主调查员与 `VerbatimEvidenceRail`
- `prototype/jiuwen_investigator.py` 实例化原生 `openjiuwen.core.single_agent.ReActAgentEvolve`，通过 `ability_manager.add_ability` 挂载 **7 个原生 `LocalFunction` 工具**：
  1. `inspect_manuscript_span`（按段落 ID 及上下文窗口精读原文与源码行号）
  2. `compute_verified_facts`（触发只读事实表复算）
  3. `run_deterministic_check`（定向调用指定确定性规则角色）
  4. `search_counterevidence`（在当前稿件段落中检索候选反证上下文）
  5. `query_audit_experience`（检索本机可审签经验库）
  6. `propose_verbatim_patch`（强制先通过逐字匹配校验再生成可复制 Diff 补丁）
  7. `verify_citation_metadata`（直接复用自 `academic-citation-connector` 的只读抗 SSRF 引文元信息核验工具，强制区分元信息匹配与全文支持）
- `prototype/jiuwen_rails.py` 继承原生 `AgentRail`：入口强制校验工具白名单与调用步数（`max_tool_calls=8`），出口自动脱敏凭据回显并按原段落逐字核验全部引文，未绑定项隔离至 `rejected_citations`（`span_unbound`），对预设越权措辞生成告警。

### 2.4 双轨 WorkSwarm 协同蜂群（一票否决与 WAL 零重复恢复）
- `prototype/swarmflow/lunheng_agentic_swarm_flow.py` 与 `prototype/swarm_agentic_worker.py` 在隔离 `.workswarm-venv` 中驱动原生 `openjiuwen.agent_teams.workflow.engine.runner.run_workflow`：
  - **Phase 1 (`map_parallel`)**：并行运行 5 类确定性规则建立权威基线；
  - **Phase 2 (`parallel` + `agent(schema=BLIND_SCHEMA)`)**：4 角色彼此隔离独立生成盲审候选（联网时调用配置的模型端点，离线演练明确标注使用本地角色夹具）；
  - **Phase 3（逐字证据闸门）**：对候选段落编号与引文执行逐字比对，未匹配项隔离为 `span_unbound`；
  - **Phase 4 (`verify`)**：对通过闸门的前 3 项候选安排最多 2 个其他角色交叉质询，保留任何 `fail` 票理由形成分歧对照卡；
  - **Phase 5 (`human()` WAL 暂停与恢复)**：写入 `journal.json` 与 `journal.json.wal`；作者补充说明及修订材料后恢复运行，原生重放已完成盲审与质询（**0 次重复模型调用**）；`BudgetLedger` 按返回用量记账并自动熔断超额质询；
  - **Phase 6（定向复核）**：仅对受修订影响的确定性规则重新计算并签发新版本审计链。

### 2.5 可审签经验记忆、`LLMCallOperator` 自演进与离线 A/B 回归门禁
- `prototype/audit_experience.py` 在本地 SQLite WAL 维护跨稿件经验库与待审提示词 Diff 提案；`prototype/evolution_arena.py` 在作者批准前提供 **4 项离线确定性 A/B 回归门禁**（CASIMIR 限定词消歧增益、QASPER 真实表文冲突防漏报、数据泄漏防漏报、`VerbatimEvidenceRail` 安全红线及提案越权文本扫描），自动以 `BLOCK_REGRESSION` 拦截宽松退化或越权注入提案并签发 SHA-256 门禁回执；通过门禁且经作者显式批准后，由 `openjiuwen.core.operator.LLMCallOperator.set_parameter("system_prompt", ...)` 注入后续调查，撤回后立即回滚。

### 2.6 原生桌面内置 WebView2 工作室与 Flagship Studio v4
- **应用内原生嵌入**：自研 125 KB C++17 零依赖原生宿主 `webview2_host.dll` 直接承载 Windows Edge WebView2，解决 Python COM 回调的 GIL 崩溃隐患；在原生桌面端 `论衡.exe` 内按 `Ctrl+Shift+S` / `F6` 即可 0ms 保态切换至完整研究工作室，与原生视图共享本地数据库、支持一键载入当前桌面稿件、快捷打开审稿回复信工坊与明暗主题联动。
- **Flagship Studio v4 交互矩阵**：Porcelain Ink / Obsidian Atelier 双主题（WCAG AA ≥ 4.5:1）、一键实稿快启、交互式五角色筛选条、智能原稿阅读器、**原稿内存沙盒试修复算与统一 `.patch` 导出**（`patch_workbench.py` + `patch_studio.js`）、**逐点审稿回复信工坊**（`rebuttal_composer.py` + `rebuttal_studio.js`）、**多数决 vs 一票否决反事实矩阵 + 4×N 投票热力图 + 4 厂商异构角色路由**（`debate_matrix.py` + `debate_visualizer.js`）、**跨版本演进对比工作台**（`version_compare.py` + `version_compare.js`）、**90 秒交互式评委导览**、悬浮 ReAct 抽屉、WorkSwarm 动态 SVG 拓扑、五维核查雷达 + 2 跳聚焦证据图谱，以及集成 `VerbatimEvidenceRail` 攻防沙盒、`AcademicCitationConnector` 抗 SSRF 沙盒与 **12 步实测轨迹交互回放器**的生态中心。

## 3. 真实开放论文语料评测与历史联网端到端实测

### 3.1 8 篇开放许可真实多文件论文语料（确定性基线）
评测集包含 8 篇固定 arXiv 版本开放许可多文件论文（开发组：QASPER、ARIES、PaperQA2、MARG；冻结组：SciFact、CASIMIR、ReviewCritique、NLPeer），每篇包含未修改原版、明确标注的合成 AuditProbe 缺陷版与修复版：
- **开发组**（v2 协议，独立 600,000 字符预算）：导入、定位、探针检出、修复关闭与重复运行一致性全部 **4/4**，表格单元格来源覆盖率 **99.68%**；
- **冻结组**（v1 协议原测量记录）：导入、定位、合成探针检出与修复关闭均为 **4/4**，外部模型调用 **0 次**（开发组与冻结组协议不同，且探针指标不外推为自然论文全量召回率）；
- **CASIMIR 真实边界案例透明披露**：冻结组 CASIMIR 原稿中，规则检出 `3,733` 与 `1,062` 样本量冲突；人工复核确认原文同一句以 `large test` / `small test` 区分两个子集，属于规则未识别规模修饰的疑似误报。该案例既作为规则边界公开保留，又成为验证轨道 B 自主调查员真实价值的试金石。

### 3.2 留存的 `deepseek-v4.1-flash` 历史联网端到端实测
源码 `demo/evidence/subproject_a/live_deepseek_e2e.json` 完整留存一次经 OpenCode Zen 网关（OpenAI 兼容协议）调用 `deepseek-v4.1-flash` 的真实运行回执：

| 实测阶段 | 实际调用的 openJiuwen 核心组件 | 实测关键结果 |
| --- | --- | --- |
| 1. 模型探活 | `openjiuwen.core.foundation.llm.Model` + OpenAI 兼容客户端 | 连通成功，耗时 2,957 ms，输入 44 / 输出 17 tokens |
| 2. CASIMIR 原稿自主调查 | `ReActAgentEvolve`、6 个 `LocalFunction`、`VerbatimEvidenceRail`、`LLMCallOperator` | 自主调用全部 6 类工具（7 次调用 / 24 步轨迹）；准确指出 `large test (3,733)` 与 `small test (1,062)` 为不同子集；候选引文逐字匹配 **4/4**，越权告警 **0**，补丁目标引文校验通过 **1/1** |
| 3. 双轨 WorkSwarm 蜂群 | `map_parallel`、`parallel/agent`、逐字闸门、`verify`、`human` WAL、`BudgetLedger` | 4 角色产出 20 个候选，逐字绑定 **20/20**，3 项进入交叉质询（该次分歧 0）；账本记录 **23,959 / 24,000 tokens**，经 WAL 从 `awaiting_author` 恢复至 `completed` 并保留 2 个版本 |

## 4. 工程验证与可复现证据链

| 验证维度 | 实测结果与可核验路径 |
| --- | --- |
| 后端、桌面、生态与发布回归 | 源码内提供后端与发布工具的 unittest 回归入口。 入口位于 `demo/prototype/tests/` 与 `demo/tools/tests/` |
| Flagship Studio 浏览器端到端验收 | 本机 Chrome 实测 QASPER/CASIMIR 导入、本地调查、审稿回复信工坊、90 秒评委导览、双主题与 320–1440px 零溢出、真实 WorkSwarm 离线演练、WAL 恢复、抗 SSRF 连接器沙盒、12 步轨迹回放器与 **6/6 全满贯生态资产**展示，详见 `demo/evidence/subproject_a/flagship_studio_validation.json` |
| 原生桌面内置 WebView2 验证 | 在主环境 `.venv` 与 `LunHeng-Portable` 嵌入式运行时均验证通过应用内 0ms 切换、明暗主题同步与弹窗 Z-order 治理（截图存于 `demo/evidence/subproject_a/09_desktop_embedded_light.png` / `10_desktop_embedded_dark.png`） |
| 30 分钟持续稳定性 | 归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项（两位自动化评委隔离配置轮流体验） |
| 6 类全满贯 Agentic Hub 生态资产 | 完整覆盖 Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team 六大类别，全部提供零密钥离线自检脚本、JSON 回执与待上传 ZIP，见 `demo/ecosystem/` 与 `demo/evidence/ecosystem/` |
| 正式演示视频 | 1920×1080，150.58 秒，H.264/AAC，完整解码通过 |

## 5. 已知限制与后续演进方向

1. **当前实现边界**：不支持扫描 PDF OCR、复杂多栏 PDF 表格版面还原、深度统计模型重训或科学创新性评审；同源模型多角色不等于独立人类专家，SHA-256 链不替代第三方司法存证。
2. **后续演进规划**：引入多学科/多语种真实开放稿件持续扩展规模限定词规则库；支持多厂商异构模型（如 DeepSeek + Qwen + ModelArts）分别担任不同盲审角色以进一步消除同源偏见；推进 5 类资产在 openJiuwen Agentic Hub 的正式上架与跨平台桌面构建。
