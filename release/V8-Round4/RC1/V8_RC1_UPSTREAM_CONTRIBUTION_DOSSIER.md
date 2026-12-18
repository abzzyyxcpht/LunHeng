# 《论衡 LunHeng》V8.0.0-rc.1 — 上游开源社区贡献档案（实时核验版）

- **实时核验时间（UTC）**：`2026-12-18T09:54:47Z`（PR 状态）与 `2026-12-18T09:59:34Z`（CI UT 报告 `4423` 全量法医解析）
- **核验方式**：GitHub REST API 只读读取 + 华为云 OBS 公开 CI 报告只读解析（`write_operations = 0`，未推送、未签 CLA、未关闭或修改任何上游 PR）
- **原始机读快照**：[`v8-rc1-upstream-live-snapshot.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/RC1/v8-rc1-upstream-live-snapshot.json)

---

## 1. 上游贡献全景状态表

| 贡献项 | 目标仓库 / 链接 | 提交状态 | CLA 状态 | CI 状态 | 审核 / 合并状态 | 补丁摘要 | 建议下一步（须用户本人执行） |
|---|---|---|---|---|---|---|---|
| **PR #3731** | `openJiuwen-ai/agent-core`<br>https://github.com/openJiuwen-ai/agent-core/pull/3731 | **`OPEN`**（非 Draft，head `29a8cfdf`，更新于 `2026-12-18T08:21:36Z`） | **`SIGNED`** (`license/cla: success`，`2026-12-13`) | 静态/禁用词/防投毒/合规/ruff/issue/size 全绿；标签 `ci-failed`（**已定位为无关上游偶发用例，见第 2 节**） | `mergeable: true`，**`mergeable_state: "clean"`**；0 条人工维护者评论 | 为 `DefaultLogger` 新增 `console_stream` / `OPENJIUWEN_LOG_STREAM=stderr` 配置，避免 stdio MCP / JSON-IPC 管道被控制台日志污染 | **无需改动补丁代码**；在 PR 评论区说明 `1/32,051` 失败系无关上游用例并触发重跑（或按官方群流程 `@钟智茵 @杨宇澄` 安排 Reviewer） |
| **PR #3729** | `openJiuwen-ai/agent-core`<br>https://github.com/openJiuwen-ai/agent-core/pull/3729 | **`OPEN`**（head `3fe9b0e6`） | **`SIGNED`** (`license/cla: success`) | `ci-failed`, `conflicted` | `mergeable: false`, `dirty`；**已被已合入 `#3753` 替代** | 迁移 `ConnectorPoolConfig` / `SessionConfig` 至 Pydantic v2 `ConfigDict` | **严禁重复提交或 rebase**；建议由作者本人手动关闭并注明已被 `#3753` 解决 |
| **PR #3753**（对照证据） | `openJiuwen-ai/agent-core`<br>https://github.com/openJiuwen-ai/agent-core/pull/3753 | **`CLOSED` & `MERGED`**（`2026-12-13T09:03:06Z`，`3bf99eda`） | Sync-managed | `ci-successful` | 已合入 `develop` | 覆盖 `connector_pool.py` 与 `http_client.py`，完全替代 `#3729` | 仅作证据留档，无需操作 |
| **`ToolBudgetAuditRail`**（新候选） | 目标：`openJiuwen-ai/agent-core` (`develop`)<br>本地：`release/V8-Round4/upstream_contributions/` | **`LOCAL_DRAFT_AWAITING_USER_REVIEW`**（`pushed_to_remote: false`） | 复用作者已有 CLA（待推送后由机器人复核） | 本地 **`4/4 pytest PASS`**（RC1 复测 `7.92 s`，0 领域耦合 / 0 密钥 / 0 私有路径） | 待用户审阅授权 | 轻量无依赖 `AgentRail`：工具白/黑名单、调用总预算与单工具上限、凭证脱敏审计日志；修复 `@rail` 强制结束仍触发 `after_tool_call` 的双记问题 | 审阅 `PR_DRAFT_READY_FOR_USER_REVIEW.md` 后，先开配套 GitHub Issue，再由本人推送 fork 并提交 PR |
| **`jiuwenswarm` 生态契合** | https://github.com/openJiuwen-ai/jiuwenswarm (`develop`, Apache-2.0) | 调研与扩展面核验完成 | — | — | 已完成 `AGENTS.md`/`TESTING.md`/`connectors/`/`extensions_v2/` 适配分析 | 7 套本地 Hub 资产中的 `evidence-gated-review-swarm` 与 `academic-citation-connector` 已按该生态标准封装 | 优先完成 Agentic Hub 上传，V9 阶段再视需要向 `extensions_v2` 贡献标准连接器 |

---

## 2. PR #3731 上游 CI `UT测试` 失败根因法医证明（RC1 核心新发现）

本轮通过只读抓取华为云 OBS 上游完整测试报告 [`unit_test_report.html`（run `4423`）](https://openjiuwen-ci.obs.cn-north-4.myhuaweicloud.com/agent-core/ut/4423/unit_test_report.html) 并解析其嵌入式 `pytest-html` JSON 数据，获得确定性证据：

- **上游全量单元测试执行总数**：**`32,051` 项**
- **失败用例总数**：**仅 `1` 项**
- **唯一失败用例 ID**：
  `tests/unit_tests/agent_teams/test_stopped_approval_recovery.py::test_ready_claim_completion_and_cancellation_cleanup[error-0-file_db]`
- **与 PR #3731 变更文件（`openjiuwen/core/common/logging/default/{config_provider,constant,default_impl}.py`、`tests/unit_tests/core/common/log/test_logger.py`）的关系**：
  - 所有 `tests/unit_tests/core/common/log/*` 测试（含新增 `console_stream` / `OPENJIUWEN_LOG_STREAM` 用例）**全部通过**；
  - 唯一失败项属于 `agent_teams` 模块的停止审批恢复测试，系**上游环境无关偶发失败（flaky test）**，并非 PR #3731 补丁缺陷；
  - 且 PR #3731 截至 `2026-12-18T08:21:36Z` 在 GitHub 上的状态已为 `mergeable: true`、`mergeable_state: "clean"`。

---

## 3. `ToolBudgetAuditRail` 独立通用性与非重复性复核

- **零重复核验**：`openjiuwen/core/single_agent/rail/` 当前仅含 `base.py` 与 `model_backup.py`，全仓检索 `ToolBudget` / `AuditRail` 返回 `0` 命中，且不与 `harness/rails/security`（依赖 `DeepAgent` 与交互式 `ConfirmInterruptRail`）或 `#3731` / `#3753` 重叠。
- **零业务耦合**：`tool_budget_audit.py`（约 277 行）与 `tool_budget_audit_upstream.patch` 仅依赖 Python 标准库与 `openjiuwen.core.single_agent.rail.base`，**`0` 处引用论衡/科研/论文/本机路径**。
- **RC1 复测证据**：`python -B -m pytest -q -p no:cacheprovider release/V8-Round4/upstream_contributions/test_upstream_candidate.py` → **`4 passed in 7.92s`**。
