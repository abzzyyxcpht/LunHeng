# 论衡（LunHeng）核心技术方案（Flagship V5）

## 1. 场景痛点与方案创新

科研作者在反复修订论文手稿与实验表格时，常出现摘要/正文与表格数值脱节、训练/测试样本交叉、结论过度外推、图表编号悬空、修改一处却遗漏关联章节或审稿回复难以精确定位等问题。传统文本检索无法理解“同一方法、同一指标、同一划分”的结构约束；而直接把全文交给通用大模型评审，又面临三大痛点：
1. **数值与引文幻觉**：模型容易编造原文不存在的句子或算错混淆矩阵与准确率分母；
2. **多智能体群聊从众**：多数决投票会抹平少数但决定性的反证意见；
3. **黑盒不可复现**：缺少外发授权控制、预算上限、长任务断点恢复与修订影响追溯机制，团队领域经验也无法可控沉淀。

论衡 Flagship V5 提出**“确定性事实内核 + openJiuwen ReAct 自主调查 + VerbatimEvidenceRail 逐字护栏 + 自主科研任务规划 DAG & WAL 恢复 + 科研一致性影响网络 + WorkSwarm 一票否决双轨蜂群 + A/B 门禁护航自演进 + 原生桌面内置现代极简工作室”**一体化方案，将“可复算事实”与“可审计推理”彻底解耦又紧密协同。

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
  - **Phase 2 (`parallel` + `agent(schema=BLIND_SCHEMA)`)**：4 角色彼此隔离独立生成盲审候选（支持 DeepSeek / ModelArts / Qwen / MiniMax 4 厂商异构角色路由配置；联网时调用配置端点，离线演练明确标注使用本地角色夹具）；
  - **Phase 3（逐字证据闸门）**：对候选段落编号与引文执行逐字比对，未匹配项隔离为 `span_unbound`；
  - **Phase 4 (`verify`)**：对通过闸门的前 3 项候选安排最多 2 个其他角色交叉质询，保留任何 `fail` 票理由形成分歧对照卡与多数决 vs 一票否决反事实矩阵；
  - **Phase 5 (`human()` WAL 暂停与恢复)**：写入 `journal.json` 与 `journal.json.wal`；作者补充说明及修订材料后恢复运行，原生重放已完成盲审与质询（**0 次重复模型调用**）；`BudgetLedger` 按返回用量记账并自动熔断超额质询；
  - **Phase 6（定向复核）**：仅对受修订影响的确定性规则重新计算并签发新版本审计链。

### 2.5 可审签经验记忆、`LLMCallOperator` 自演进与离线 A/B 回归门禁
- `prototype/audit_experience.py` 在本地 SQLite WAL 维护跨稿件经验库与待审提示词 Diff 提案；`prototype/evolution_arena.py` 在作者批准前提供 **4 项离线确定性 A/B 回归门禁**（CASIMIR 限定词消歧增益、QASPER 真实表文冲突防漏报、数据泄漏防漏报、`VerbatimEvidenceRail` 安全红线及提案越权文本扫描），自动以 `BLOCK_REGRESSION` 拦截宽松退化或越权注入提案并签发 SHA-256 门禁回执；通过门禁且经作者显式批准后，由 `openjiuwen.core.operator.LLMCallOperator.set_parameter("system_prompt", ...)` 注入后续调查，撤回后立即回滚。

### 2.6 原生桌面内置 WebView2 工作室与 Flagship Studio 全链路工作台
- **应用内原生嵌入**：自研 125 KB C++17 零依赖原生宿主 `webview2_host.dll` 直接承载 Windows Edge WebView2，解决 Python COM 回调的 GIL 崩溃隐患；在原生桌面端 `论衡.exe` 内按 `Ctrl+Shift+S` / `F6` 即可 0ms 保态切换至完整研究工作室，与原生视图共享本地数据库、支持一键载入当前桌面稿件、快捷打开审稿回复信工坊与 V5 明暗主题双向联动。
- **全链路工作台能力**：集成原稿内存沙盒试修复算与统一 `.patch` 导出（`patch_workbench.py`）、逐点审稿回复信工坊（`rebuttal_composer.py`）、多数决 vs 一票否决反事实矩阵与 4×N 热力图（`debate_matrix.py`）、跨版本演进对比工作台（`version_compare.py`）、90 秒交互式评委导览、悬浮 ReAct 抽屉、WorkSwarm 动态 SVG 拓扑、五维核查雷达 + 2 跳聚焦证据图谱、`VerbatimEvidenceRail` 实时攻防沙盒、`AcademicCitationConnector` 抗 SSRF 沙盒与 **12 步实测轨迹交互回放器**。

### 2.7 Flagship V5 全面进化四大核心突破
1. **V5 现代极简视觉系统与智能阅读器 Pro（`v5_modern.css`、`v5_reader_pro.js`、`desktop_widgets.py`）**：彻底淘汰传统泛黄/旧纸背景与厚重胶囊堆叠，建立冷色调中性色体系（Light `#f7f8fa`/`#ffffff`/`#0f172a`、Dark `#090d12`/`#10151c`/`#f1f5f9`，WCAG AA 实测最小对比度 Light **5.12:1** / Dark **6.76:1**），统一单色 14px SVG 图标并同步改造 Windows 原生桌面调色板；阅读器 Pro 新增可折叠章节大纲 TOC（含工单密度点）、全文实时检索（Enter/Shift+Enter 逐条跳转高亮）与逐字引文一键复制。
2. **多项目科研工作空间、12 维投稿就绪中心与 CLI `readiness`（`projects_store.py`、`submission_readiness.py`、`v5_projects_hub.js`、`cli.py`）**：以 SQLite WAL 持久化管理多项目、置顶/归档、历史复审会话关联与自定义核对清单；针对当前稿件按真实规则覆盖与声明检出执行 12 维确定性投稿就绪评估（目标结论、样本量、表文一致性、统计复算、图表编号、参考文献、复现细节、数据/代码、伦理/IRB、利益冲突、作者贡献、待办工单闭环），每项均可直跳原稿证据并导出 Markdown 清单，**坚持不捏造无依据综合评分**；终端同步开放 `python -m prototype.cli readiness <file> --no-git [--json|--markdown]`。
3. **自主科研任务规划智能体（DAG）与持久化恢复中心（`task_planner.py`、`v5_planner_studio.js`）**：按自然语言目标动态编排 8 类真实核查与分析工具 DAG（确定性核查、只读事实复算、12 维投稿就绪、科研一致性网络、反证检索、引文核验、回复信草稿、版本对比），每步独立落盘 SQLite WAL 检查点，支持 `pause_after_step` 暂停后 **0 重复计算续跑**、失败重试、任务取消与 Markdown 报告导出；并在 `Ctrl+K` 全局命令面板中原生集成中英文自然语言意图路由（`POST /api/agent/command-route`）。
4. **科研一致性网络、主张—证据—反证矩阵与修订影响传播地图（`consistency_network.py`、`v5_consistency_view.js`）**：自动按规范论文结构拆解章节并执行图表编号交叉引用审计（精确检出悬空引用与未引用图表）；仅依托工单锚点、同段归属、表格引用、同指标账本 4 类确定性证据边构建 **零虚构连线** 的影响传播 SVG（点击任意工单即时高亮牵连章节、表格与关键主张并一键跳转原稿或沙盒试修）；主张矩阵严格标注 `deterministic_fact` 与 `heuristic_extraction`，8 维方法可复现性清单明确声明“未检出描述不直接判错”。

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
| 后端、V5、桌面、CLI/MCP、生态与设计系统回归 | 源码内提供后端与发布工具的 unittest 回归入口。；另执行 V5 全量专项集成测试 **136/136 PASS**（含设计系统 8/8、多项目与 12 维就绪 9/9、任务规划 DAG 10/10、科研一致性网络 5/5、CLI/MCP 兼容 6+26/32 等）与 **3/3 原生桌面测试 PASS**，入口位于 `demo/prototype/tests/` 与 `demo/tools/tests/` |
| Flagship Studio V5 多视口 Playwright 视觉与交互验收 | 本机 Chrome 实测 **22/22 PASS**，覆盖 `1920×1080` / `1440×900` / `1280×800` / `1024×768` / `390×844` 五种视口明暗双主题零水平溢出，以及阅读器 Pro、12 维投稿就绪、任务规划 DAG 暂停/恢复、科研一致性影响地图、沙盒试修、回复信工坊、一票否决矩阵、A/B 门禁、版本对比与生态沙盒全链路，详见 `demo/evidence/subproject_a/flagship_studio_validation.json` |
| 原生桌面内置 WebView2 与免安装版验证 | 在主环境 `.venv` 与 `LunHeng-Portable` 嵌入式运行时均验证 V5 现代配色、应用内 0ms 切换、明暗主题同步与弹窗 Z-order 治理（截图存于 `demo/evidence/subproject_a/09_desktop_embedded_light.png` / `10_desktop_embedded_dark.png`） |
| 30 分钟持续稳定性 | 归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项（两位自动化评委隔离配置轮流体验；注：该回执采集于 Windows 发行基线阶段，V5 前端与扩展模块完成后已做全量自动化回归与多视口实测） |
| 6 类全满贯 Agentic Hub 洁净环境验真 | `demo/tools/verify_all_ecosystem_clean.py` 在剥离 `PYTHONPATH` 与凭据的独立临时沙箱逐包解压并实测全部 6 份上传 ZIP，**6/6 PASS、0 密钥泄露**，回执存于 `demo/evidence/ecosystem/v5_clean_env_audit.json` |
| 正式演示视频 | 1920×1080，149.41 秒，H.264/AAC，完整解码通过 |

## 5. 已知限制与后续演进方向

1. **当前实现边界**：不支持扫描 PDF OCR、复杂多栏 PDF 表格版面还原、深度统计模型重训、综合打分或科学创新性评审；结构启发式主张提取与 8 维方法可复现性清单仅作定位与核查辅助，不将未检出直接判为研究错误；同源模型多角色不等于独立人类专家，SHA-256 链不替代第三方司法存证。
2. **后续演进规划**：引入多学科/多语种真实开放稿件持续扩展规模限定词规则库；推进异构多厂商真模型联调基准评测、6 类资产在 openJiuwen Agentic Hub 的正式公开上架以及 macOS/Linux 跨平台桌面构建。
