# 论衡 LunHeng — 基于 openJiuwen 的可信科研证据与投稿准备智能体

- **参赛团队**：不爱吃冻梨队（科研赛道）
- **赛事阶段**：openJiuwen 智能体创新大赛 · DEMO 开发阶段（当前版本：**V8.0.0** 正式竞赛版）
- **公开源码仓库**：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0；默认分支 `main` 对应正式版）
- **正式发布页**：https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0

## 一、一句话定位与为什么必须是 Agent

《论衡》面向科研作者投稿与返修场景，核查**正文/表格/图表数值矛盾、过度因果断言、摘要冒充全文支持、同源伪独立印证以及跨轮修订状态断裂**。普通聊天机器人会编造引文、替作者草率下结论；纯脚本又不会理解语义、动态路由专家或在人工关口协商恢复。

论衡的解法是**双轨可信智能体架构**：
1. **确定性事实轨道（Track A）**：所有数值复算、状态机与权限规则由本机可复算引擎完成，并默认通过真实 `openjiuwen.core.workflow.Workflow` 三阶段图编排执行（`quality_v2` → `expert_collaboration` → `ticket_readiness`），0 模型 Token 也有真实框架 Session 与节点轨迹。
2. **受约束语义智能体轨道（Track B）**：基于 openJiuwen `ReActAgentEvolve` + 7 个原生 `LocalFunction` 工具 + `ContextEngineConfig` 做自主工具调查；基于 WorkSwarm `SwarmFlow` 做多角色并行审查与 `human()` WAL 暂停恢复。模型与语义专家只产出**候选建议**，受 `VerbatimEvidenceRail` 逐字引文护栏约束。
3. **人类作者绝对主权**：模型/Agent 试图关闭工单、批准长期任务或晋升经验规则一律触发后端 **HTTP 403** 硬拦截；仅口头解释未改正文时定向复核保持未关闭。全部确认写入防篡改 SQLite SHA-256 哈希链。

## 二、评委三步快速体验（零 API Key 可完成主链路）

### 方式 A：Windows 10/11 免安装便携版（最推荐，无需装 Python）
1. 在 [https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0](https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0) 下载 **`LunHeng-v8.0.0-Windows-x64-Portable.zip`**（`217.64 MB`，SHA-256：`c61e25cafbb204e2006a748fe2918a30d332a30e46cd816ed9d5e60d4f41ecbb`）。
2. 解压到任意目录（支持中文与空格路径），双击 **`论衡.exe`**。程序直接打开默认的 **V8 科研工作台**（不再停留在旧版首页）。
3. 在首页选择真实公开论文 **QASPER（CC BY 4.0）** → 点击 **“一键全链路质检与反证”** → 查看原文定位、工单 **HTTP 403** 门禁、Agent 轨迹页顶部的 **openJiuwen Workflow 编排回执** 与 **长期任务中心** 断点恢复。

### 方式 B：源码一键启动
```powershell
git clone https://github.com/abzzyyxcpht/LunHeng.git
cd LunHeng\demo
.\setup.ps1
.\start.ps1
# 浏览器打开 http://127.0.0.1:8770（默认 openjiuwen-workflow 引擎）
```
也可直接运行标准命令：
```bash
python -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```

### 方式 C：Docker Compose（需 Docker Desktop）
```bash
cd demo
docker compose up --build
# 浏览器打开 http://127.0.0.1:8770（镜像内置 benchmark 证据与独立 WorkSwarm 环境）
```

详细部署、CLI、MCP 与故障排查见 [`docs/deployment.md`](docs/deployment.md)。

## 三、核心实测指标与证据（拒绝虚报）

| 能力维度 | 真实实测结果 | 证据位置 |
|---|---|---|
| openJiuwen 默认主链路 | 桌面/Web/CLI 默认 `openjiuwen-workflow`；V8 主接口由 `Workflow.invoke` 执行 3 个 `WorkflowComponent` 阶段并返回 `session_id`、`node_trace`、各节点 SHA-256 输出摘要；离线 `llm_called=false` | `demo/prototype/openjiuwen_stage_workflow.py`、`demo/prototype/jiuwen_adapter.py` |
| 科研核查 Benchmark V4 | **48/48 PASS**（离线确定性轨道，`llm_called=false`）；历史 V3 14 例重放 FPR `0.1429 → 0.0000`；通过 0 case-ID 硬编码、随机 UUID、正文变异翻转与 4 份冻结 V3 哈希保护审计 | `demo/evidence/benchmark/v8_round4_benchmark_v4_receipt.json` |
| 长期任务与 WAL 恢复 | 严格 9 态 FSM + 步骤级 SQLite WAL；OS 强杀进程后重启恢复 `PRAGMA integrity_check=ok`、`duplicate_executions=0`；模型批准返回 HTTP 403 | `demo/prototype/long_task_center_v4.py` 及 RC1 强杀认证回执 |
| 11 态工单 V2 闭环 | 口头回复未改正文 `Resolved=0`；模型越权关单 HTTP 403；修订后定向复核实测 `312.4 ms`（对比全量 `1,293.1 ms` 提速约 4.1×） | 2026-12-19 官方便携包 17 步演练回执 |
| 模型故障韧性 | 10/10 受控故障场景安全降级、虚构引文隔离与双审计链完好；轻量状态接口不再触发重型 rail 顶层导入 | `demo/evidence/benchmark/v8_round4_model_eval_receipt.json` |
| 安全与工程稳定性 | 13/13 安全域历史认证通过；本轮 终版分支全量回归 **1879/1879 通过（0 失败 / 0 错误，跳过 0 项如实统计）**（详见 `demo/evidence/final/` 机读回执） | `demo/prototype/tests/` 与 `demo/evidence/final/` |
| Windows 双形态发行 | 便携 ZIP `217.64 MB` + NSIS 安装包 `194.10 MB`；预编译 SDK `.pyc`（不写入构建机绝对路径）消除首启大规模字节码编译；程序目录 0 SQLite 写入、卸载保留用户 DB | `LunHeng-v8.0.0-Windows-x64-Portable.zip` / `LunHeng-v8.0.0-Windows-x64-Setup.exe` |

### 诚实边界声明
- **有限基准 ≠ 开放世界准确率**：48 例离线基准与历史冻结集仅验证规则精度、防退化与证据定位可靠性，不外推为任意学科、扫描版无文字层 PDF 或真实同行评审的 100% 准确率。系统不预测论文录用概率、不替代人类同行评审、不绕过付费墙。
- **在线多模型对照评测**：当前本机进程与系统用户/机器环境中均未配置 DeepSeek / DashScope / ModelArts 等有效余额 Key；历史 DPAPI 中的 MiniMax 端点曾实测返回 `HTTP 402 insufficient_balance_error`（已归类为外部计费阻塞，不记为模型能力失败）。因此异构双供应商在线对比仍诚实保持 `Pending External API Credentials`：付费调用 0 次、Token/成本为 `null`、11 项对比指标为 `null`，不以离线规则或 Mock 分数冒充。已完成的真实替代验证为：6 供应商 9/9 适配契约、10/10 本地回环故障注入降级（含超时、429、402、500、断网、损坏 JSON、空回复、虚构引文 `span_unbound` 隔离、模型试图关单被 HTTP 403 拦截）及 21/21 单元测试。在线多供应商一键复现脚本已随仓库提供（`demo/tools/run_v8_online_comparison.py`），密钥配置后可直接产出真实 11 指标回执。
- **真实用户研究**：外部真实科研人员用户研究当前仍为 `Pending User Study`（参与人数 `N=0`，人工可用性指标保持 `null`），绝不将 Playwright 自动化测试冒充人类受试者。已提供 20 分钟精简版 6 任务执行包（含知情同意书模板、任务脚本、匿名 CSV 模板与自动汇总脚本，位于仓库 `docs/user_study/`），招募到真实参与者后可直接采集并回填。
- **离线 Track B 边界**：无有效模型 Key 时，“动态专家”输出明确标记 `offline_deterministic`（0 次模型调用、`tokens=null`），属于规则与证据模板分析而非真人专家或在线 LLM 思辨。

## 四、openJiuwen 生态使用深度

| openJiuwen 能力 | 版本 | 在默认核心业务链路中的真实作用 | 主要源码位置 |
|---|---|---|---|
| `Workflow` / `WorkflowComponent` / `Start` / `End` | `openjiuwen 0.1.19.post2`（WorkSwarm 子环境 `0.1.19`） | 默认 V8 三阶段主分析图与 5 角色 + Chair 证据审计图编排，离线确定性节点同样由框架执行 | `demo/prototype/openjiuwen_stage_workflow.py`、`jiuwen_adapter.py` |
| `AgentRail` → `VerbatimEvidenceRail` | `0.1.19.post2` | 工具白名单、调用预算封顶、逐字引文绑定与 `span_unbound` 隔离、密钥脱敏 | `demo/prototype/jiuwen_rails.py` |
| `LocalFunction` + `ToolCard` | `0.1.19.post2` | 7 个调查工具与科研复算工具原生注册给 ReAct 智能体 | `demo/prototype/jiuwen_investigator.py` |
| `ReActAgentEvolve` + `ContextEngineConfig` + `LLMCallOperator` | `0.1.19.post2` | 自主工具调查、上下文预算控制与经审签的经验提示演进 | `demo/prototype/jiuwen_investigator.py`、`audit_experience.py` |
| WorkSwarm / `SwarmFlow` | `workswarm 0.2.7` / 便携版内置 `0.1.19` SwarmFlow 引擎 | `map_parallel` 并行检查、`human` 人工关口暂停与 journal/WAL 恢复、一票否决保留异议 | `demo/prototype/jiuwen_swarm.py`、`swarm_worker.py` |
| FastMCP 3 + 官方 `mcp` SDK 双兼容 | `fastmcp 3.4.9` / `mcp 1.30.0` | 6 个确定性核查 MCP 工具，支持 stdio 与 Native MCP；兼容便携包 `fastmcp-slim` | `demo/prototype/mcp_service.py`、`tools/serve_mcp.py` |

## 五、openJiuwen 生态贡献（实时核验时间 `2026-12-22T07:12:47.992112Z`）

### 5.1 Agentic Hub 生态资产：覆盖全部 6 大类，7 套全部正式上架并通过线上包复用实测

以下数据由 `python -m tools.snapshot_v8_ecosystem` 实时调用 Hub 公开 API、免登录下载线上 ZIP 并剥离凭据运行 verify 脚本，再用 Chromium 逐一打开公开页面核验渲染得出：

| 类别 | 资产名称 | 版本 | 公开状态 | 线上包实测 | 公开详情链接 |
|---|---|---|---|---|---|
| Skill | `research-source-audit`（科研源稿确定性一致性审计技能） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/a26ea43e94e743128aa51dcee4bd94f3) |
| Skill | `scientific-quality-v2-skill`（五大学科科研质量核查技能） | `1.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/13c86f1ebd0c4a1689d81f68d705083e) |
| SwarmSkill | `evidence-gated-review-swarm`（证据闸门与一票否决双轨蜂群模板） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/dd9ae524b4344a958e6f83d9a99dc66b) |
| Plugin | `verbatim-evidence-rail-plugin`（论衡逐字与多模态证据护栏插件） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/37cbb0524cae49ef97198d91d467b489) |
| Connector | `academic-citation-connector`（标准化开放学术引文与元数据连接器） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/102e5780358f470395087b88f28feb07) |
| Expert | `scientific-reproducibility-expert`（科研统计复算与可复现性审查专家） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/e912ecc1afcf4ea1a41c148610f68808) |
| Expert Team | `research-audit-expert-team`（科研论文投稿前双轨证据预审专家团） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/da997888fedf4310aa34f7081b010705) |

- 发布账号：`yexinchen`；全部资产 `moderation_status = APPROVED`、`visibility = public`、`publish_result = publish_success`。
- **线上包复用实测**：从 `https://agentichub.openjiuwen.com/api/v1/plugins/{asset_id}/download` 下载的线上包中，**6 套无需外部仓库即可独立 verify 通过**；`research-source-audit` 按 SKILL.md 明示契约配合公开源码仓 `--repo` 验证 CLI / FastMCP / Native MCP 三端一致性，7/7 退出码均为 0。

### 5.2 上游开源社区 Issue / PR 贡献

GitHub API 实时统计本团队账号在 `openJiuwen-ai` 组织累计提交 **10 个 PR**：**1 个已合并、8 个开放待审、1 个主动关闭（被上游同类修复替代，不计入贡献亮点）**。主展示精选“1 项已合并 + 3 项源于本作品真实集成痛点且 CI 全绿”的 PR：

| 上游仓库与 PR | 状态（实时核验） | 与论衡工程链路的真实关系 | 链接 |
|---|---|---|---|
| `openJiuwen-ai/agent-core` PR `#4129` | **已合并（Merged · CI 全绿）** | 原创通用 ToolBudgetAuditRail 已正式合入 agent-core 上游主干，对应 Issue #4128 已关闭（completed） | https://github.com/openJiuwen-ai/agent-core/pull/4129 |
| `openJiuwen-ai/agent-core` PR `#3731` | **CI 全绿（待审）** | 源于本作品 stdio MCP / JSON-IPC 被 stdout 日志污染的真实踩坑，为 DefaultLogger 增加 stderr 配置（关联 Issue #3730，status/ACCEPTED） | https://github.com/openJiuwen-ai/agent-core/pull/3731 |
| `openJiuwen-ai/jiuwenswarm` PR `#16395` | **CI 全绿（待审）** | 源于长任务 SwarmFlow 人工关口联调：修复 CLI 把 human 回复错误发往普通聊天通道，已按评审意见补全上下文与告警 | https://github.com/openJiuwen-ai/jiuwenswarm/pull/16395 |
| `openJiuwen-ai/skillhub` PR `#361` | **CI 全绿（待审）** | 源于 Hub Skill 打包踩坑：修复 Python 安全扫描将正则/方法调用（如 model.eval()）误判为危险调用的 AST 检测（关联 Issue #360） | https://github.com/openJiuwen-ai/skillhub/pull/361 |

- `ToolBudgetAuditRail` 合入提交 SHA：`9e11bfe77bb08b9790be1a8d7ebeca83c97ae459`（2026-12-19 合入 `develop`），同步修复了评审指出的 `ToolMessage` 脱敏与并行 LIFO 配对问题，并新增真实 `AbilityManager.execute` 回归测试。

## 六、文档与合规索引

- [`docs/architecture.md`](docs/architecture.md)：整体架构图、模块职责、双状态机与数据/程序分离存储
- [`docs/technical_solution.md`](docs/technical_solution.md)：六大核心技术实现、反作弊 Benchmark 与故障降级
- [`docs/deployment.md`](docs/deployment.md)：部署、启动参数、CLI/MCP、3 分钟评委动线与 FAQ
- [`ecosystem/ecosystem_report.md`](ecosystem/ecosystem_report.md)：生态使用与贡献完整证明、调用示例与原创合规说明
- 开源许可：项目源码 Apache-2.0（`demo/LICENSE`）；第三方依赖版本/协议/用途披露于 `demo/THIRD_PARTY.md`；QASPER / SciFact 论文语料遵循 CC BY 4.0 并保留署名。

## 七、团队介绍

**不爱吃冻梨队**：团队独立完成科研证据确定性内核、多模态图表与跨论文证据网络、五大学科质量规则包、动态专家与非多数决裁决、openJiuwen Agent/WorkSwarm 深度集成、9 态长期任务中心、Windows 原生与便携发行工程，以及 7 套社区生态资产和上游开源修复。团队坚持“所有指标可复现、所有外部阻塞如实披露”的科研诚信原则。
