# 《论衡 LunHeng》V8.0.0 openJiuwen 生态使用与贡献说明

- **版本**：V8.0.0 正式竞赛版
- **公开源码仓**：https://github.com/abzzyyxcpht/LunHeng
- **生态实时核验时间（UTC）**：`2026-12-22T07:12:47.992112Z`
- **自动核验工具**：`demo/tools/snapshot_v8_ecosystem.py`（回执 `demo/evidence/ecosystem/v8_final_ecosystem_snapshot.json`，当前 `all_core_evidence_verified = true`）

## 一、openJiuwen 生态使用：组件、接入方式与核心业务链路

| openJiuwen 能力 | 锁定版本 | 接入方式与调用链 | 在作品中的实际职责 | 验证证据 |
|---|---|---|---|---|
| `Workflow` / `WorkflowComponent` / `Start` / `End` / `create_workflow_session` | `openjiuwen==0.1.19.post2`（WorkSwarm 环境 `0.1.19`） | Web/桌面/CLI 默认 `--engine openjiuwen-workflow`；`/api/v8/workspace/pipeline` → `run_stage_workflow` → `Workflow.invoke` | 把质量 V2、专家反证、工单/投稿就绪度 3 个真实业务阶段组织成框架有向图执行并记录节点轨迹 | `test_v8_final_workflow_and_packaging.py`（断言 `engine=openjiuwen-workflow`、3 节点与真实 session_id） |
| 并行角色图 `Workflow`（自定义 `WorkflowComponent`） | `0.1.19.post2` | `/api/review` 在 `openjiuwen-workflow` 模式下 → `jiuwen_adapter.run_review` | 5 个证据角色组件并行计算 + Chair 汇聚、未变化证据哈希复用与结果完整性签名校验 | `test_jiuwen.py`（运行确认 3 项确认项与复审关闭验证） |
| `AgentRail` 继承护栏 `VerbatimEvidenceRail` | `0.1.19.post2` | 挂载于 `ReActAgentEvolve` 的 before/after 工具与输出回调 | 强制引文逐字命中原稿段落、拦截 `span_unbound` 幻觉、工具白名单、最大 8 次工具预算与密钥脱敏 | `test_jiuwen_rails.py`、`model_resilience` 场景 9（虚构引文隔离） |
| `LocalFunction` + `ToolCard` | `0.1.19.post2` | `build_investigator_tools()` 构建 7 个原生工具传给 ReAct | 原文窗口读取、精确事实复算、规则核查、BM25 反证检索、经验查询、逐字补丁提案、DOI/arXiv 元数据核验 | `test_jiuwen_investigator.py` |
| `ReActAgentEvolve` + `ContextEngineConfig` + `LLMCallOperator` | `0.1.19.post2` | 用户点击“AI 调查员”并开启联网授权 → `investigate_workspace` → ReAct 循环 | 多步自主工具规划与调用、上下文 token 预算、基于已审签经验的系统提示动态演进 | `test_jiuwen_investigator.py`；在线需有效 Key（当前外部条件见下） |
| WorkSwarm `SwarmFlow` 与 `openjiuwen.agent_teams.workflow.engine` | `workswarm==0.2.7` + `openjiuwen==0.1.19` | `jiuwen_swarm.py` / `AgenticSwarmRunner` 经 JSON-stdio 调用隔离解释器 `prototype.swarm_worker` | 五角色 `map_parallel`、阶段流转、`human()` 人工回应关口、journal/WAL 断点恢复与 `verify()` 一票否决 | `test_agentic_swarm_flow.py`、`test_swarmflow_review.py`；便携版实测 `available: true` |
| 隐私日志配置与 `ProviderType` 映射 | `0.1.19.post2` | `privacy_logging.configure_private_sdk_logging()` + `llm_bridge.build_openjiuwen_model_configs` | 防止 SDK 默认 stdout 日志污染 stdio MCP/IPC 协议帧；统一 6 供应商协议客户端配置 | `test_v8_round4_model_resilience.py`（21/21） |
| FastMCP / 官方 `mcp` / 内置纯 stdio 三层回退 | `fastmcp==3.4.9`、stdlib JSON-RPC | `mcp_service.build_server()` + `tools/serve_mcp.py` stdio | 向外部 Agent / Claude / Cursor 等客户端暴露 6 个确定性核查工具，CLI 与 MCP 返回逐字段一致 | `test_mcp_service.py`、`test_v5_cli_mcp_parity.py` 及便携 slim 回退测试 |

### 接入深度改进与效果对比（本轮真实改造）

| 维度 | 改进前（RC1 默认状态） | 改进后（V8.0.0 正式版） |
|---|---|---|
| V8 一键全链路接口编排 | 纯 Python 函数顺序直调，响应中无框架图 session 证据 | 由真实 `openjiuwen.core.workflow.Workflow` 三节点图执行，返回 `session_id` 与每节点耗时/哈希，前端可查看 |
| 评委默认入口引擎 | `desktop_web.py`、`quickstart.py`、CLI 默认均为 `offline-rules`，绕过 Workflow | 桌面、quickstart（有 SDK 时）、server CLI 默认全部走 `openjiuwen-workflow`；`start.ps1` 与 Docker 一致 |
| 桌面首屏与导航 | 启动后先落 Tk 旧核查视图，侧栏 13 个按钮平铺、模型徽标在离线时仍显示具体模型名易误导 | 桌面自动进入 V8 工作台；Web 根路径默认 V8；高级旧入口折叠；模型徽标明确显示“模型未调用” |
| 便携版 MCP 服务 | 导入 `from fastmcp import FastMCP` 在 `fastmcp-slim` 下直接抛 `ImportError` | 自动回退到内置纯 stdio JSON-RPC 服务端（无 pywin32 依赖），6 工具自检与真实 stdio 调用均实测通过 |
| 便携版冷启动与回执 | SDK 未预编译 `.pyc` 导致首次导入数十秒；模型韧性接口顶层加载重 rail 且找不到包外回执路径 | 打包预编译 `.pyc`（无构建机路径泄漏）+ 后台预热线程 + 180s 冷窗口；模型韧性状态接口 <5s 且不加载 rail，回执随包内置 |
| 生态贡献证明可核验性 | 报告写“已上传待审核”“PR OPEN”，无公开详情 URL | 7/7 已 `APPROVED` 公开上架 + 线上 ZIP 下载实跑 verify **7/7 通过** + 浏览器详情页 **7/7 渲染通过**；PR `#4129` **已合并** |

> **Track B 在线模型外部条件说明**：当前本机进程与系统用户/机器环境中均未配置 DeepSeek / DashScope / ModelArts 等有效余额 Key；历史 DPAPI 中的 MiniMax 端点曾实测返回 `HTTP 402 insufficient_balance_error`（已归类为外部计费阻塞，不记为模型能力失败）。因此异构双供应商在线对比仍诚实保持 `Pending External API Credentials`：付费调用 0 次、Token/成本为 `null`、11 项对比指标为 `null`，不以离线规则或 Mock 分数冒充。已完成的真实替代验证为：6 供应商 9/9 适配契约、10/10 本地回环故障注入降级（含超时、429、402、500、断网、损坏 JSON、空回复、虚构引文 `span_unbound` 隔离、模型试图关单被 HTTP 403 拦截）及 21/21 单元测试。在线多供应商一键复现脚本已随仓库提供（`demo/tools/run_v8_online_comparison.py`），密钥配置后可直接产出真实 11 指标回执。

## 二、openJiuwen Agentic Hub 生态资产贡献（6 大类 7 套全部上架）

| 类别 | 资产名称 | 版本 | 公开状态 | 线上包实测 | 公开详情链接 |
|---|---|---|---|---|---|
| Skill | `research-source-audit`（科研源稿确定性一致性审计技能） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/a26ea43e94e743128aa51dcee4bd94f3) |
| Skill | `scientific-quality-v2-skill`（五大学科科研质量核查技能） | `1.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/13c86f1ebd0c4a1689d81f68d705083e) |
| SwarmSkill | `evidence-gated-review-swarm`（证据闸门与一票否决双轨蜂群模板） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/skills/dd9ae524b4344a958e6f83d9a99dc66b) |
| Plugin | `verbatim-evidence-rail-plugin`（论衡逐字与多模态证据护栏插件） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/37cbb0524cae49ef97198d91d467b489) |
| Connector | `academic-citation-connector`（标准化开放学术引文与元数据连接器） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/102e5780358f470395087b88f28feb07) |
| Expert | `scientific-reproducibility-expert`（科研统计复算与可复现性审查专家） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/e912ecc1afcf4ea1a41c148610f68808) |
| Expert Team | `research-audit-expert-team`（科研论文投稿前双轨证据预审专家团） | `2.0.0` | 正式上架（APPROVED） | 独立 verify 通过 | [公开详情](https://agentichub.openjiuwen.com/assets/da997888fedf4310aa34f7081b010705) |

### 2.1 线上发布与复用证明（非概念文档、非本地草稿）

1. **平台状态**：全部 7 套通过 Hub 公开接口确认 `moderation_status = APPROVED`、`visibility = public`、`publish_result = publish_success`、`has_pending_skill_version = False`，公开详情页在 Chromium 无登录状态下完整渲染中文名称、发布者 `yexinchen` 与“下载”按钮。
2. **线上包可执行性**：从 Hub 公开下载接口拉取线上 ZIP（而非本地源目录），在全新系统临时目录中运行：
   - 清除所有 `API_KEY` / `API_TOKEN` / `ACCESS_TOKEN` 环境变量并移除外部 `PYTHONPATH`；
   - 校验 ZIP CRC 并运行包内自带 `scripts/verify_*.py`；
   - 结果 **7/7 退出码为 0**（`evidence-gated-review-swarm` 与 `research-audit-expert-team` 使用隔离 WorkSwarm 解释器，其余在干净消费环境运行）。其中 `research-source-audit` 按其 `SKILL.md` 明示的公开源码仓契约传入 `--repo` 实测 CLI 退出码、FastMCP 工具调用与 Native stdio MCP 三端结果哈希一致。
3. **线上资产版本**：`scientific-quality-v2-skill` 为 `1.0.0`，其余 6 套为 `2.0.0`，均带 `LICENSE`（Apache-2.0）、`SKILL.md` 或资产清单、示例与验证脚本。

### 2.2 代表性资产的独立使用示例

- **`verbatim-evidence-rail-plugin`（Plugin）**：导入 `VerbatimEvidenceRail`（继承 `openjiuwen.core.single_agent.rail.AgentRail`），传入原稿文档、允许工具白名单和最大调用预算即可挂载到 `ReActAgent`；任意其他法律/财报/代码审计项目均可复用，不依赖论衡 UI。
  ```python
  from verbatim_evidence_rail import VerbatimEvidenceRail
  rail = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=8)
  ```
- **`evidence-gated-review-swarm`（SwarmSkill）**：领域无关五阶段双轨 SwarmFlow 模板，示例使用法务 MSA 合同样本验证双盲、逐字闸门、一票否决保留异议与 WAL 恢复 0 重复模型调用（沙箱实测 `phase1_llm_calls=7, wal_resume_llm_calls=0`），可直接迁移到合同、财报或代码审查流水线。
- **`academic-citation-connector`（Connector）**：`AcademicCitationConnector` 统一 Crossref / arXiv / OpenAlex 查询，支持注入离线 `transport`，强制 5 级访问权限分类、SSRF 域名与内网 IP 阻断、3xx 禁止跳转与付费墙零绕过，并可直接导出 `openjiuwen` `LocalFunction`。
- **`scientific-reproducibility-expert`（Expert）**：基于 `fractions.Fraction` 有理数精确混淆矩阵与半 ULP 舍入区间复算，导出 4 个 `LocalFunction`，可嵌入任何实证科研或评测 Agent。

## 三、向 openJiuwen 社区贡献的 Issue / PR（实时状态 `2026-12-22T07:12:47.992112Z`）

| 上游仓库与 PR | 状态（实时核验） | 与论衡工程链路的真实关系 | 链接 |
|---|---|---|---|
| `openJiuwen-ai/agent-core` PR `#4129` | **已合并（Merged · CI 全绿）** | 原创通用 ToolBudgetAuditRail 已正式合入 agent-core 上游主干，对应 Issue #4128 已关闭（completed） | https://github.com/openJiuwen-ai/agent-core/pull/4129 |
| `openJiuwen-ai/agent-core` PR `#3731` | **CI 全绿（待审）** | 源于本作品 stdio MCP / JSON-IPC 被 stdout 日志污染的真实踩坑，为 DefaultLogger 增加 stderr 配置（关联 Issue #3730，status/ACCEPTED） | https://github.com/openJiuwen-ai/agent-core/pull/3731 |
| `openJiuwen-ai/jiuwenswarm` PR `#16395` | **CI 全绿（待审）** | 源于长任务 SwarmFlow 人工关口联调：修复 CLI 把 human 回复错误发往普通聊天通道，已按评审意见补全上下文与告警 | https://github.com/openJiuwen-ai/jiuwenswarm/pull/16395 |
| `openJiuwen-ai/skillhub` PR `#361` | **CI 全绿（待审）** | 源于 Hub Skill 打包踩坑：修复 Python 安全扫描将正则/方法调用（如 model.eval()）误判为危险调用的 AST 检测（关联 Issue #360） | https://github.com/openJiuwen-ai/skillhub/pull/361 |

### 3.1 重点合入贡献详情（非“仅提交未接受”）

- **PR `#4129` `ToolBudgetAuditRail`**：
  - 链接：https://github.com/openJiuwen-ai/agent-core/pull/4129
  - 状态：**已合并（Merged）**，合入时间 `2026-12-19T05:32:38Z`，merge commit `9e11bfe77bb08b9790be1a8d7ebeca83c97ae459`，合并目标分支 `openJiuwen-ai:develop`。
  - 关联 Issue：`#4128`（https://github.com/openJiuwen-ai/agent-core/issues/4128），状态 **CLOSED / completed**（`status/DONE`）。
  - 社区价值：零外部重依赖的 `AgentRail`，提供工具白/黑名单、总调用预算与单工具预算上限、逐次调用审计与多类密钥脱敏（含 `ToolMessage` 内容脱敏与多捕获组契约文档化），修复了早期 AI 审查指出的并行 LIFO 配对、正则泄密、帧泄漏与并发问题，上游全量 CI（含 32,000+ 单测、ruff、静态/合规检查）全绿。
- **3 项 CI 全绿待审 PR 的闭环故事**：它们不是为凑数随手提的补丁，而是论衡集成链路上的三个真实断点：
  1. MCP stdio 通道需要纯 JSON 协议帧 → 发现 `DefaultLogger` 写死 `sys.stdout` → 提出 `console_stream`（PR `#3731`，Issue `#3730` 已被官方标记 `status/ACCEPTED`，rebase 后 `ci-successful`）。
  2. SwarmFlow `human()` 关口在 CLI 下收到作者回复却路由到普通 chat → 修复 `chat.swarmflow_reply` 参数与上下文透传（jiuwenswarm PR `#16395`，已回应并修复机器人评审 P2/P3，`ci-successful`）。
  3. Hub Skill 打包 Python 正则/代码示例时被内容安全扫描误判 → 改 AST 扫描并补测试（skillhub PR `#361` + Issue `#360`，`ci-successful`）。

## 四、原创性与第三方开源合规（FAQ Q40）

- **团队自主原创**：核心确定性引擎、五学科规则包、多模态与跨论文证据网络、动态专家与反伪独立算法、工单 V2 与长期任务中心、零前端重框架原生 JS UI（无第三方打包 React/Vue 库）均由团队自主开发。RC1 核算口径下团队原创有效代码 `197,903` 行（原型 Python `116,282` + 原生前端 `48,499` + 构建/工具/C 启动器 `33,122`），终版在其上新增轻量编排模块与测试；仓库内逐字复制的第三方业务源码为 **`0` 行（0%）**，远低于 ≤30% 要求。
- **第三方依赖披露**：运行依赖通过标准 pip 清单安装，不将第三方包源码混入业务目录。`openjiuwen`、`workswarm`、`fastmcp` 为 Apache-2.0，`mcp` 为 MIT，`pypdf` 为 BSD-3-Clause；完整名称、版本、来源、许可证与用途见仓库 `demo/THIRD_PARTY.md` 与 CycloneDX SBOM。
- **数据合规**：内置演示论文 QASPER（`2021.naacl-main.365`）与 SciFact 为 CC BY 4.0 开放许可并附来源署名；合成探针与临床合成病例均明确标注“合成/受控注入”，不冒充自然发生缺陷统计，不使用任何未授权个人敏感数据或隐私稿件。
- **Git 与工程透明**：远端公开仓库保留可追溯的分支、tag 与 Release；本终版在 `release/v8.0.0-final` 分支以小步可审 commit 开发并规划合入 `main`，不伪造历史提交时间。GitHub Secret Scanning 无告警；安全扫描能力开关如实披露。
