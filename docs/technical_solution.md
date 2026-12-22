# 《论衡 LunHeng》V8.0.0 核心技术方案与实现验证

## 1. 双轨认知隔离与逐字证据护栏（防幻觉底座）

- **Track A（确定性复算）**：对 Word、LaTeX 多文件 ZIP、文字层 PDF、Markdown、CSV 逐行预测与图表结构化数值做本地解析与精确计算。LaTeX 不编译、不执行（拒绝 `\write18`），ZIP 拒绝路径穿越、符号链接、加密与异常压缩比；DOCX/SVG 防 XXE，像素图限制最大像素防解压炸弹。
- **Track B（模型候选建议）**：`VerbatimEvidenceRail` 在 `AgentRail` 回调层对模型输出的每条引文做 NFKC/连字归一化后的原文连续子串校验；段落 ID 不存在或引文无法在对应段落命中时统一隔离为 `span_unbound` 并扣留，绝不进入已核验证据。配合 `allowed_tools`、最大工具调用预算与正则密钥脱敏（已上游合入 `agent-core` 的同类通用护栏见 PR `#4129`）。

## 2. 默认主链路：openJiuwen Workflow 三阶段图编排

V8 一键全链路 `POST /api/v8/workspace/pipeline` 由 `openjiuwen_stage_workflow.run_stage_workflow` 构建并调用真实 `Workflow` 图：

1. **`quality_v2` 节点**：执行五大学科版本化规则包与 A/B/C 统计认识论分级（无原始数据时仅做一致性提示，绝不声称完成原始数据复算；不适用条款记 `not_applicable` 不扣分），产出质量分析、风险项与最高优先核查议题。
2. **`expert_collaboration` 节点**：执行动态专家 Kahn DAG 路由与五阶段独立反证流程，按 7 信号审计来源/后端/规则独立性；离线时明确输出 `offline_deterministic` 与 `majority_vote_used=false`，未触发专家标记 `not_executed`，不伪造多位独立人类审稿人。
3. **`ticket_readiness` 节点**：自动同步 11 态工单 V2、聚合主题簇、生成可解释判断卡、跨论文证据网络摘要与 12 维投稿准备度，验证 SHA-256 审计链并返回完整报告。

三个阶段在框架内顺序执行，返回 `orchestration` 对象（含 `engine='openjiuwen-workflow'`、真实 `session_id`、`node_trace` 耗时与输出 SHA-256），前端在状态条与 Agent 轨迹页直接展示。

## 3. 自主调查 Agent 与人在环蜂群

- **ReAct 自主调查**：`jiuwen_investigator.py` 注册 `inspect_manuscript_span`、`compute_verified_facts`、`run_deterministic_check`、`search_counterevidence`、`query_audit_experience`、`propose_verbatim_patch`、`verify_citation_metadata` 共 7 个原生 `LocalFunction`。提示词强制“不得口算统计指标、引文必须先读原文、补丁必须逐字存在”；`ContextEngineConfig` 控制上下文预算；经验演进通过 `LLMCallOperator` 生成提案，须经作者批准与 A/B 回归门禁方可生效，可审计回滚。
- **WorkSwarm 人在环**：五类确定性角色经 `map_parallel` 并行执行，模型候选经证据闸门后进入交叉质询与 `verify()` 一票否决（保留少数派反证，禁止多数票吞没冲突），随后 `human()` 挂起并写入 journal/WAL；作者补充真实修订材料后恢复同一次运行，已完成的模型轮次不重复扣费调用。

## 4. 长期任务与作者主权门禁

- 长期任务中心将长流程持久化为 5 步 DAG 检查点；真机强杀 OS 进程后重启仅执行未完成步骤（实测 `duplicate_executions=0`），避免重复模型计费或重复副作用。
- 所有关键终审动作区分 `author` 与 `model/agent/system`：后者触发 `TaskAuthorityError` / `EpistemicPermissionError`（HTTP 403）并写入审计链，模型在界面上即使诱导用户也无法通过接口直接改库关单。

## 5. 异构模型韧性网关与真实评测边界

`model_resilience_v4.py` 支持 OpenAI 与 Anthropic 双协议映射 6 类供应商（OpenAI-Compatible、DeepSeek、DashScope、ModelArts、MiniMax、Anthropic）：
- 配置层拒绝明文内嵌 Key、非本机明文 HTTP、带查询串 URL 和非法超时参数；外发稿件文本必须显式 `consent=True`（或 `allow_external_transmission=True`），并对作者行/邮箱/ORCID 脱敏。
- 统一错误分类区分 `external_billing_blocked_402`、`rate_limited_429`（尊重 `Retry-After`）、超时、5xx、断网、JSON/Schema 损坏、空响应、虚构引文与模型越权冲突，全部保留确定性 Track A 结果平滑降级。
- 本轮模型韧性轻量接口与 SDK 重型初始化解耦，模型韧性状态查询不再加载 `jiuwen_rails`。

### 在线多模型状态
当前本机进程与系统用户/机器环境中均未配置 DeepSeek / DashScope / ModelArts 等有效余额 Key；历史 DPAPI 中的 MiniMax 端点曾实测返回 `HTTP 402 insufficient_balance_error`（已归类为外部计费阻塞，不记为模型能力失败）。因此异构双供应商在线对比仍诚实保持 `Pending External API Credentials`：付费调用 0 次、Token/成本为 `null`、11 项对比指标为 `null`，不以离线规则或 Mock 分数冒充。已完成的真实替代验证为：6 供应商 9/9 适配契约、10/10 本地回环故障注入降级（含超时、429、402、500、断网、损坏 JSON、空回复、虚构引文 `span_unbound` 隔离、模型试图关单被 HTTP 403 拦截）及 21/21 单元测试。在线多供应商一键复现脚本已随仓库提供（`demo/tools/run_v8_online_comparison.py`），密钥配置后可直接产出真实 11 指标回执。

## 6. Benchmark V4 与反作弊审计

- **48 例分层**：V3 修复后工作流 14 例 + V3 对抗 12 例 + 12 项历史弱点回归 + 10 项五大学科新增高难案例，覆盖 5 学科与 14 个工作流阶段。
- **结果（离线确定性轨道）**：48/48 PASS，Precision/Recall/F1 = 1.0000（22 正例 / 26 负例），Evidence Coverage 100%；历史 V3 14 例修复前 FPR `0.1429` 降至 `0.0000`。有限合成与开放论文分层分别标注（12 例真实公开论文分层、36 例合成受控分层）。
- **反作弊证据**：核心引擎静态扫描 `0` 案例 ID 硬编码；动态随机 UUID 用例结果稳定；注入文本变异可将判定从 `False` 精确翻转为 `True`；4 份 Round 3 冻结基准文件 SHA-256 前后一致；无分母指标一律返回 `null` 而非 `0` 或 `1`。
- **明确限制**：有限案例上的 100% 仅用于防回归，不代表开放世界审稿准确率。真实外部基线与在线多模型结果一旦具备有效凭据，由 `demo/tools/run_v8_online_comparison.py` 在同集上产出单 LLM 基线 vs 论衡双轨的实测对照回执。

## 7. 终版工程验证摘要

终版分支全量回归 **1879/1879 通过（0 失败 / 0 错误，跳过 0 项如实统计）**（详见 `demo/evidence/final/` 机读回执）。此外已通过：官方 V8 Playwright 6 标签 × 5 视口验收 19/19（0 横向溢出、0 非预期控制台错误、0 HTTP 5xx）、13 类异常输入安全拒绝与强杀恢复演练、13 域安全测试套件回归。终版打包物在全新解压副本上再次执行便携版专项验证（WorkSwarm 可用性、MCP 6 工具、模型韧性冷查询与核心 10 步闭环）。

### 30 分钟持续稳定性与容器隔离实测

- **最终便携包 30 分钟长稳 PASS**（`--engine openjiuwen-workflow`）：被测包 `LunHeng-v8.0.0-Windows-x64-Portable.zip`（SHA-256 `c61e25cafbb204e2006a748fe2918a30d332a30e46cd816ed9d5e60d4f41ecbb`）在全新解压副本上由 4 路并发模拟评委持续压测。
  - 循环负载时长 `1815.0` s（另收尾 `0.88` s），总请求 **20648** 次，错误 **0** 次；V8 三阶段编排 pipeline **646/646** 成功；退出后端口释放 `True`。
  - 延迟：P50 `33.39` ms，P95 `947.73` ms，最大 `22727.12` ms；句柄数 `264 → 278`（峰值 `315`）；后台真实 Workflow 预热 `24.534` s 完成。
- **并发可靠性治理前后对照（同口径 4 路混合负载）**：治理前旧包在同一 30 分钟长稳中出现 `23` 次错误（存档回执 `v8_final_soak_pre_fix_baseline.json`，pipeline 仅 `389/402`、P95 `1393.07` ms、最大 `62160.93` ms、收尾排空 `90.45` s），首轮治理后仍有少量集中窗口超时与 6.4GB RSS 峰值。逐层定位出的三大根因：①健康检查先于 Workflow 懒加载注册返回就绪，首批并发撞冷初始化；②`QualityRuleStore` 等 Store 每次请求实例化均重跑建表 DDL 与内置规则播种（19 处调用点）且单例 `__init__` 并发重入，高并发下触发 SQLite 写锁与 `database table is locked`；③`run_stage_workflow` 图组件 `_StageComponent` 执行完成后仍被内部对象图驻留，其闭包回调持续持有大体积阶段上下文 `ctx`（完整质量报告、专家结果与工单全集）与原稿。对应修复：按库路径复用无状态 Store 实例并加实例级 `_init_lock` 串行初始化、`create_server` 启动时同步预初始化全部 V8 Store（每库仅初始化/播种一次，方法内每次新开独立连接）；后台预热真实执行最小 Workflow 图与 `run_review` 并在健康检查暴露 `workflow_prewarm_ready`（长稳计时前等待就绪）；在 `run_stage_workflow` 的 `finally` 中立即置空 `comp.callback` 斩断闭包引用（实测不手动 GC 连续 40 次真实 pipeline 的 RSS 由 `246.2` MB 收敛至平台期 `252.4` MB）；另补齐响应头写入断连保护、5xx 服务端私有异常日志与长稳期防休眠功耗状态保护。最终长稳实现 `20648` 次请求 `0` 错误、RSS 峰值降至 `1003.64` MB。
- **Docker 隔离端到端验收**：`passed=true`；`docker compose build` 退出码 `0`，默认引擎 `openjiuwen-workflow`，V8 pipeline 编排接入 `True`，内置 Benchmark V4 `48/48` 可用 `True`，容器内 WorkSwarm 可用 `True`，MCP 工具数 `6`，容器重启后卷数据持久化（SQLite 文件与探针项目 API 双向校验）`True`；测试后临时容器与卷已自动清理（`True`）。
