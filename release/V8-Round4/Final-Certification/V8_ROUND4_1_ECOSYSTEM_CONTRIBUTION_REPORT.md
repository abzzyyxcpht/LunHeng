# 《论衡 LunHeng》V8 Round 4.1 — openJiuwen 生态使用与贡献边界清晰证明报告

本报告严格区分 **openJiuwen 框架已有能力**、**论衡自研创新能力**、**对上游的真实代码贡献** 与 **尚待人工发布的生态资产**，杜绝将他人框架包装为自研，也绝不虚报线上状态。

---

## 1. 真实集成并调用的 openJiuwen 社区组件

| openJiuwen 组件 | 版本 / 位置 | 论衡中的真实调用方式 |
|---|---|---|
| `openjiuwen` (`agent-core`) | `0.1.19.post2`（锁定安装于 `.venv` 与 V8 Windows 打包 `runtime/studio-sdk/`） | 1. 继承 `openjiuwen.core.single_agent.rail.AgentRail` 构建 `VerbatimEvidenceRail`；<br>2. 调用 `openjiuwen.core.foundation.tool.LocalFunction` 暴露科研核查与引文连接器工具；<br>3. 使用 `openjiuwen.core.common.logging.log_config.configure_log_config` 实施隐私日志静默；<br>4. 映射 `ProviderType`（OpenAI / Anthropic / DeepSeek / DashScope / ModelArts）与 ReActAgent 工作流编排。 |
| `WorkSwarm` (`jiuwenswarm`) | `0.2.7`（独立 `.workswarm-venv`） | 在 `evidence-gated-review-swarm` 与 `jiuwen_swarm.py` 中通过 `SwarmFlow`（`map_parallel` / `parallel` / `verify` / `human`）运行多专家盲审、一票否决与 WAL 人工暂停恢复。 |
| `FastMCP` / Native stdio MCP | 6 工具 100% 一致性验证 | 将科研一致性审计与定向复核以标准 MCP 工具暴露给 openJiuwen 及外部 Agent 客户端。 |

---

## 2. 论衡项目自行研发的核心原创能力

- **确定性科研证据引擎**：LaTeX/DOCX/PDF/CSV 无编译安全解析、有理数精确混淆矩阵复算、12 项 EA 历史弱点通用算法修复（`EA-01` ~ `EA-12`）。
- **深层科研质量引擎 V2**：5 大学科版本化规则包、A/B/C 三级统计认识论分层、6 级主张强度矩阵与作者独占候选规则 A/B 回归门禁。
- **多模态科研图表 V2 与跨论文证据网络 V2**：11 类图表 5 级溯源、100x 比例/百分比归一化、反 p 值二分谬误冲突归因、7 信号证据独立性审计。
- **长期科研任务中心 (`long_task_center_v4.py`)**：对齐 openJiuwen HyperAgent / AgentOS 长期数字主体理念的 9 态严格 FSM、SQLite WAL 步骤级零重复断点恢复（已通过真机进程强杀实测）、状态驱动主动跟进与项目隔离受治理经验回滚。
- **异构模型韧性网关 V4 (`model_resilience_v4.py`)**：6 供应商契约审计、HTTP 402/429/500/断网/空响应/越权关单 10 类故障降级与防篡改 SHA-256 审计链。

---

## 3. 上游真实 PR 核验与新增通用贡献候选

> 经认证 `gh` 只读 API 核验快照时间戳：`2026-12-17T15:14:50Z`（`write_operations = 0`；后续 `2026-12-18` 复探遇本机 `127.0.0.1:443` 不可达，已诚实记录于 `v8-round4-ecosystem-receipt.json`）。

| 目标仓库 / PR | 当前核实状态 | CLA / CI / 冲突事实 | 建议人工操作 |
|---|---|---|---|
| `openJiuwen-ai/agent-core` **PR #3731** (`console_stream` stdout/stderr) | **`OPEN`**（非 Draft，`mergeable=true`，`mergeable_state=blocked`） | **CLA 已签**（`license/cla: success`，`2026-12-13T04:31:52Z`）；Bot CI 静态/合规/ruff 全绿，唯一阻塞为 **`UT测试: FAILED`**；0 条人工维护者评论。 | 由作者核查上游 `UT测试` 失败详情后酌情补充提交，无需重复签 CLA。 |
| `openJiuwen-ai/agent-core` **PR #3729** (`ConfigDict` 迁移) | **`OPEN`**（`mergeable=false`，`dirty`，`conflicted`） | CLA 已签；**已确认被上游已合并 PR `#3753`**（`merged_at: 2026-12-13T09:03:06Z`，`3bf99eda`）完全覆盖相同两文件。 | **禁止重复提交或强推**；建议作者手动关闭 `#3729` 并引用 `#3753`。 |
| `openJiuwen-ai/jiuwenswarm` | `develop` · Apache-2.0 · 7,018 Stars | 审计 `AGENTS.md`/`TESTING.md`/`SECURITY.md` 与 `connectors/`、`extensions_v2/`、`sdks/` 扩展面。 | 后续可对接 `Swarm Skills Hub` 与 `extensions_v2/`。 |
| **新增本地候选补丁：`ToolBudgetAuditRail`** | **`LOCAL_DRAFT_AWAITING_USER_REVIEW`**（`pushed_to_remote=false`） | 位于 `release/V8-Round4/upstream_contributions/`（含 `tool_budget_audit.py`、minimal `.patch`、`test_upstream_candidate.py` **4/4 PASS**、PR 草案），0 业务耦合、0 密钥/路径泄露。 | 经作者审阅确认并授权后，由作者自行推送 fork 并提 PR。 |

---

## 4. 尚待人工发布的生态内容（诚实列明）

1. **7 套 Agentic Hub ZIP**（`Pending Manual Upload`）：本地洁净沙箱 7/7 PASS，需团队成员登录 `https://agentichub.openjiuwen.com/` 按 `V8_ROUND4_1_HUB_FINAL_INDEX.md` 上传。
2. **`ToolBudgetAuditRail` 上游 PR**：等待用户审阅 `PR_DRAFT_READY_FOR_USER_REVIEW.md` 后再决定是否推送。
3. **PR #3731 UT 排查 & PR #3729 手动关闭**：严格等待仓库所有者本人操作，Agent 绝不代签 CLA、绝不擅自 push 或操作上游仓库。

---

## 5. FAQ Q40 原创代码比例合规与复赛生态提分建议（截止 `2026-12-27 23:59`）

1. **FAQ Q40（除 openJiuwen 官方组件外，第三方开源项目有效代码占比 ≤ 30%）合规说明**：
   - 官方确认该比例按**作品有效业务代码量**核查（重点看核心架构、Agent 编排逻辑、工作流及核心业务逻辑自主原创性），通用第三方依赖库需在文档中声明来源、版本、开源协议及具体用途。
   - 《论衡》全部 `357` 份核心源码（证据引擎、科研质量引擎 V2、多模态图表 V2、跨论文网络 V2、动态专家反证 V2、9 态长期任务中心、阅读器/工单 V2、模型韧性网关与零前端第三方重框架原生 JS/CSS UI）均由团队 **100% 原创自主编写**；全部第三方 Python 依赖包（来源、精确版本、开源许可证与用途）均已在 `demo/THIRD_PARTY.md` 与 `v8-round4-release-manifest.json` 透明列明。
2. **上游 Issue / PR 生态分最大化路径**：
   - **优先提交至 GitHub**（官方明确优先推荐 GitHub，GitHub 与 GitCode 任一提交通道均计分且无需跨平台重复提交；Issue 无需审核且可直接写入提交文档）。
   - **PR 催审**：待 `PR #3731` 修复上游 `UT测试` 或将本地已通过 4/4 pytest 的通用护栏 `ToolBudgetAuditRail` 提交为新 PR 并通过 CLA/Bot 检查后，可在赛事群内 `@钟智茵 @杨宇澄` 附上 GitHub PR 链接申请分配 Reviewer 跟进。
   - **线上决赛准备**：DEMO 阶段选前 49 支队伍（前 30 支晋级约 1 月底的线上决赛，支持派代表通过腾讯会议/WeLink 参加），本版提供的免密钥离线可运行 Windows 安装/免安装包 + 清晰演示视频 + 完整技术文档完全对齐评委体验规范。
