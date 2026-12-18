# 《论衡 LunHeng》V8 Round 4.1 — 长期运行数字主体与任务中心深度认证报告

- **认证脚本**：`demo/tools/verify_v8_round4_1_long_task_hardening.py`
- **原始机读回执**：`release/V8-Round4/Final-Certification/v8-round4-1-long-task-cert-receipt.json`
- **认证时间（UTC）**：`2026-12-18T05:43:21Z`（总耗时 `10,898.91 ms`）
- **认证总结论**：**`all_passed = true`**（全真多进程 HTTP API + CLI + SQLite WAL 强制杀进程恢复实测）

---

## 1. 严格 9 态生命周期与并发幂等性认证（Section 2.1）

- **完整 9 态定义与实测覆盖**：
  - 定义状态集：`pending`、`planning`、`running`、`awaiting_human`、`paused`、`recoverable`、`completed`、`failed`、`cancelled`
  - 直接从落盘 SQLite 表 `task_audit_log_v4` 检出全部 **9/9** 真实迁移态（`all_9_states_exercised_live = true`）。
- **非法迁移拦截**：
  - 从终态 `cancelled` 发起 `resume` → HTTP **`400`** 拦截（`InvalidTaskTransitionError`）；
  - 从终态 `completed` 发起 `pause` → HTTP **`400`** 拦截。
- **并发与幂等安全**：
  - 6 线程并行发送 12 次读/暂停混合请求至同一任务 → 全部返回 HTTP **`200`**，**0 个 HTTP 5xx**，**0 次 `database is locked`**，无状态静默覆盖。

---

## 2. 真实操作系统进程强杀 (`proc.kill()`) 与 SQLite WAL 零重复恢复认证（Section 2.2）

> 严格杜绝“仅在内存中保留状态伪造恢复”——本认证启动两个独立 OS 子进程（`PID 50912` → 强杀 → `PID 77140`），仅共享磁盘目录中的真实 SQLite WAL 文件：

| 认证项 | 实测结果 | 证据值 |
|---|---|---|
| 进程 1 创建并执行步骤 1–2 后暂停 | **PASS** | `PID = 50912`，`status = paused`，`checkpoint_seq = 2` |
| 操作系统级硬杀（`proc1.kill()`，无优雅退出） | **PASS** | `hard_kill_exit_code = 1` |
| 强杀后直接检查磁盘 SQLite WAL 完整性 | **PASS** | `PRAGMA integrity_check = "ok"`，`PRAGMA journal_mode = "wal"` |
| 启动全新独立进程 2 挂载同一目录 | **PASS** | `PID = 77140`（`distinct_os_processes = true`），读回 `status = paused`，`checkpoints = 2` |
| 进程 2 发起 `resume` 续跑剩余 DAG | **PASS** | 复用 `["step_1_quality_v2", "step_2_expert_collab_v2"]`，**`duplicate_executions = 0`**，推进至 `awaiting_human` |
| 跨库关联工单持久化检查 | **PASS** | `v8_workspace_v2.sqlite3` 持久化关联工单 `9` 张 |
| `model` 尝试代作者确认完成任务 | **PASS** | HTTP **`403`**（`TaskAuthorityError`）严格拦截 |
| `author` 显式确认完成终审 | **PASS** | `status = completed`，SHA-256 哈希链 `valid = true` |

---

## 3. 状态驱动主动跟进认证（Section 2.3）

- 实时派生 `14` 条待跟进提醒，完全来自真实 SQLite 持久化记录：
  - `pending_author_tickets`: `9`
  - `revision_impact_unrechecked`: `1`（记录修订未复核后自动生成）
  - `unresolved_quality_blockers`: `2`
  - `interrupted_tasks_resumable`: `2`
- **无状态变化幂等性**：连续两次轮询 `GET /api/v8/tasks/followups` 返回完全一致的 `followup_id` 集合（`idempotent_without_state_change = true`），绝不重复制造新提醒。
- **零虚假后台 / 零越权外发**：`zero_fake_background_jobs = true`，`unauthorized_outbound_messages = 0`。

---

## 4. 受治理经验记忆、项目隔离与回滚认证（Section 2.4）

- **跨项目严格隔离**：`cert_proj_b` 查询任务、主动跟进、经验记录数均为 **`0`**（`cross_project_b_zero_leak = true`）。
- **未审批经验严禁入生产**：`unapproved_in_production_count = 0`。
- **A/B 回归门禁不可绕过**：对尚未通过回归测试的候选规则直接发起作者审批 → HTTP **`400`** 拒绝（`ab_regression_gate_blocks_unregressed_approval = true`）。
- **回滚权限与真实生效**：
  - `model` 发起回滚 → HTTP **`403`** 拦截；
  - `author` 发起回滚 → HTTP **`200`**，记录回滚计数生效且追加写入 SHA-256 防篡改审计链。
- **CLI 与 UI 三层对齐**：`prototype.cli v8-tasks` 退出码 `0` 且输出一致 JSON；Playwright 实测第 6 标签页「长期任务中心」全交互与 5 视口 `0px` 溢出通过。
