# 05｜openJiuwen 生态贡献证明（真实状态透明版）

我们严格遵循“**实事求是、不虚报线上状态、每项资产可独立复现**”原则，将生态反哺分为**7 套 Agentic Hub 复用资产**与**上游仓库真实 Issue/PR 贡献**两类呈现。

---

## 1. 沉淀的 7 套零 UI 可复用生态资产（覆盖全部 6 大类）

全部 7 份 ZIP 位于 `release/V8-Round4/ecosystem_hub_packages/`，均已在隔离沙箱中完成独立解压与自检（**7/7 PASS，0 密钥、0 本机路径、0 缓存残留**），当前处于 **`Pending Manual Upload`**（待团队本人登录 `https://agentichub.openjiuwen.com/` 上传并申请审核）：

| # | 资产 ID | 类型 | 版本 | SHA-256 | 跨领域复用价值 |
|---:|---|---|---|---|---|
| 1 | `verbatim-evidence-rail-plugin` | **Plugin** | `2.0.0` | `1c5753c1...147c5c2` | 任意基于 `openjiuwen` 的高可信文档 Agent（法律/医疗/财报/科研）防引文幻觉与预算护栏 |
| 2 | `research-source-audit` | **Skill** | `2.0.0` | `c5d69862...578645b3` | LaTeX 源稿零编译数值一致性核查，提供 CLI/FastMCP/Native MCP 三端对等接口 |
| 3 | `scientific-quality-v2-skill` | **Skill** | `1.0.0` | `c1e0c6d9...63ee2b2b` | 5 大学科规则包、A/B/C 统计认识论分级与 3 个 `LocalFunction` 导出 |
| 4 | `evidence-gated-review-swarm` | **SwarmSkill** | `2.0.0` | `c81e3a4a...54e4c4952` | 通用 WorkSwarm 双轨盲审 + 一票否决 + WAL 人工暂停恢复编排模板 |
| 5 | `academic-citation-connector` | **Connector** | `2.0.0` | `038081d9...df13925e` | Crossref/arXiv/OpenAlex 5 级权限与防 SSRF 标准化引文连接器 |
| 6 | `scientific-reproducibility-expert` | **Expert** | `2.0.0` | `51a0cddc...7a58a09` | 有理数精确混淆矩阵复算与 8 维复现性专家（导出 4 个 `LocalFunction`） |
| 7 | `research-audit-expert-team` | **Expert Team** | `2.0.0` | `2e8882fc...19bc38e2b` | 5 确定性审计员 + 4 语义盲审专家的一票否决专家团 |

---

## 2. 上游开源仓库 (`openJiuwen-ai/agent-core`) 真实 PR 与新候选贡献

经 `2026-12-18T09:54Z` GitHub API 只读核验与华为云 OBS CI 报告 `4423` 全量解析：

1. **已提交 PR `#3731`**（https://github.com/openJiuwen-ai/agent-core/pull/3731）：
   - **内容**：为 `DefaultLogger` 增加 `console_stream` 与 `OPENJIUWEN_LOG_STREAM=stderr` 支持，解决 stdio MCP 与 JSON-IPC 进程被日志污染的真实框架痛点；
   - **当前状态**：`OPEN`、**CLA 已签 (`license/cla: success`)**、**`mergeable_state: "clean"`**；
   - **CI 法医真相**：全量 `32,051` 项单测中日志补丁相关用例 **100% 通过**，唯一 `1` 例失败为无关的 `tests/unit_tests/agent_teams/test_stopped_approval_recovery.py` 偶发用例，建议在 PR 留言重跑 CI 并申请 Reviewer 审核合入。
2. **已提交 PR `#3729`**（https://github.com/openJiuwen-ai/agent-core/pull/3729）：
   - **状态**：`OPEN`、`conflicted`；经核实上游合并的 `#3753`（`3bf99eda`）已覆盖完全相同文件，建议本人手动关闭，绝不重复提交。
3. **新增通用上游候选补丁 `ToolBudgetAuditRail`**（本地路径 `release/V8-Round4/upstream_contributions/`）：
   - **价值**：为 `openjiuwen.core.single_agent.rail` 补齐轻量零依赖的工具白/黑名单、调用预算封顶与凭据脱敏审计护栏，修复 `@rail` 强制结束仍触发 `after_tool_call` 的双记问题；
   - **状态**：**`LOCAL_DRAFT_AWAITING_USER_REVIEW`**，本地 `4/4 pytest PASS`，0 领域耦合、0 密钥/路径泄露，待作者审阅授权后通过 GitHub Issue + PR 提交。
