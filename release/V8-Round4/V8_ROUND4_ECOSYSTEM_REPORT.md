# 《论衡 LunHeng》V8.0 Round 4 — openJiuwen 生态激活与上游贡献报告

- **审计脚本**：`demo/tools/audit_v8_round4_ecosystem.py`
- **原始机读回执**：`release/V8-Round4/validation/v8-round4-ecosystem-receipt.json`（`all_passed = true`）
- **实时只读 GitHub 快照**：`release/V8-Round4/validation/v8-round4-upstream-live-snapshot-20261217T151450Z.json`（经认证 `gh` 只读采集，`write_operations = 0`）
- **7 份生态资产发布索引**：`release/V8-Round4/V8_ROUND4_HUB_RELEASE_INDEX.md`

---

## 1. 上游仓库与历史 PR 实时只读核验结果（Part C1）

> 核验时间：`2026-12-17T15:14:50Z`（已认证 `gh` 只读 Bearer 采集，0 次写操作、0 次 push、0 次合并；`2026-12-18T04:34:15Z` 复探时本机出口 `127.0.0.1:443` 不可达，已诚实记录并原样保留经认证快照）。

### 1.1 `openJiuwen-ai/agent-core` PR #3731（`console_stream` stdout/stderr）
- **状态**：`OPEN`（非 Draft，未合并，`mergeable = true`，`mergeable_state = blocked`，分支 `fix/logging-console-stderr-stream` -> `develop`，HEAD `29a8cfdf`）
- **CLA 真实状态纠正**：**已签署！**（`license/cla` commit status 为 `success` — `"Contributor License Agreement is signed."`，更新时间 `2026-12-13T04:31:52Z`；`CLAassistant` 最新评论徽章为 `signed`，更新于 `2026-12-13T04:06:17Z`）。此前 Round 3 非认证抓取仅见到更早历史评论，本轮已彻底核实纠正，**无需重复签署 CLA**。
- **真实阻塞原因**：标签为 `ci-failed`；Bot CI 任务表中 `静态检查`/`禁用词扫描`/`防投毒检查`/`开源合规检查`/`ruff codecheck`/`issue关联检查`/`pr size检查` 全部 `SUCCESS`，唯一失败项为 **`UT测试: FAILED`**（0 条人类维护者评论）。
- **人工后续动作**：由仓库作者复核上游 `UT测试` 失败日志并酌情补充修复提交后，等待维护者审查合入。

### 1.2 `openJiuwen-ai/agent-core` PR #3729（Pydantic `ConfigDict` 迁移）
- **状态**：`OPEN`（`mergeable = false`，`mergeable_state = dirty`，标签 `["ci-failed", "conflicted"]`，CLA 已签于 `2026-12-13`）
- **已被上游合并替代确认 (`superseded_confirmed = true`)**：上游同步 PR **`#3753`**（`fix(common): migrate ConnectorPoolConfig and SessionConfig to Pydantic v2 ConfigDict`）已于 `2026-12-13T09:03:06Z` 合入 `develop`（`merge_commit_sha = 3bf99eda649799c09f618c279b346edfe44bc781`），覆盖完全相同的两个核心文件（`connector_pool.py`、`http_client.py`）。
- **人工后续动作**：**严禁重复提交或强推 PR #3729**；建议作者在 GitHub 手动关闭 `#3729` 并注明已被 `#3753` 覆盖。

### 1.3 `openJiuwen-ai/jiuwenswarm` 仓库审计
- **默认分支**：`develop` · **开源协议**：`Apache-2.0` · **Stars**：`7,018`（最近推送 `2026-12-17T15:13:52Z`）
- **贡献规范文件**：`AGENTS.md`、`TESTING.md`、`CODEREVIEWER`、`COMMITTER`、`SECURITY.md`
- **可复用集成面**：`connectors/`、`jiuwenswarm/extensions_v2/`、`sdks/python/`、`Swarm Skills Hub (https://swarmskills.openjiuwen.com/)`。

---

## 2. 新增通用上游贡献候选补丁（Part C2：`ToolBudgetAuditRail`）

- **目标仓库与模块**：`openJiuwen-ai/agent-core`（`develop`）→ `openjiuwen/core/single_agent/rail/tool_budget_audit.py`
- **本地交付目录**：`release/V8-Round4/upstream_contributions/`
  - `tool_budget_audit.py`（纯通用工具调用预算、允许/拒绝列表、递归参数密钥脱敏与 SHA-256 哈希链审计 Rail，**0 条论衡业务耦合**）
  - `tool_budget_audit_upstream.patch`（最小化标准 unified diff，含 `__init__.py` 导出）
  - `test_upstream_candidate.py`（针对本机已安装 `openjiuwen==0.1.19.post2` 实测 **4/4 PASS in 8.73s**）
  - `UPSTREAM_CONTRIBUTION_ASSESSMENT.md` & `PR_DRAFT_READY_FOR_USER_REVIEW.md`
- **卫生审计**：`domain_leaks = 0`、`secret_leaks = 0`、`local_path_leaks = 0`
- **当前提交状态**：**`LOCAL_DRAFT_AWAITING_USER_REVIEW`**（`pushed_to_remote = false`，严格尊重人工授权边界，未自动 push 或提 PR）。

---

## 3. 7 份 Agentic Hub 生态资产洁净沙箱实测（Part C3：7/7 PASS）

所有 7 份 ZIP 均已按字节一致复制至 `release/V8-Round4/ecosystem_hub_packages/`，并在**完全隔离的临时沙箱目录**（清除 `PYTHONPATH`/`VIRTUAL_ENV`/密钥环境变量）完成 CRC-32、zip-slip、PNG 图标头、文档/版本/安全声明/许可证、0 密钥/0 本地路径/0 缓存残留、以及内置 `scripts/verify_*.py` 独立执行验收（exit code = 0）：

| 顺序 | 资产 ID | 类型 | 版本 | 沙箱实测 | 卫生扫描（密钥/路径/缓存） | 上架状态 |
|---:|---|---|---|---|---|---|
| 1 | `verbatim-evidence-rail-plugin` | Plugin | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 2 | `research-source-audit` | Skill | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 3 | `scientific-quality-v2-skill` | Skill | 1.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 4 | `evidence-gated-review-swarm` | SwarmSkill | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 5 | `academic-citation-connector` | Connector | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 6 | `scientific-reproducibility-expert` | Expert | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |
| 7 | `research-audit-expert-team` | Expert Team | 2.0.0 | PASS (`exit=0`) | `0 / 0 / 0` | `Pending Manual Upload` |

> **诚实声明**：全部 7 份 ZIP 在本机洁净沙箱 **7/7 PASS**，但因 `https://agentichub.openjiuwen.com/` 需团队账号人工登录与发布确认，当前状态一律标注 **`Pending Manual Upload`**，绝不冒充已线上上架。完整上传表单文案、标题、标签、版本说明与 SHA-256 见 `V8_ROUND4_HUB_RELEASE_INDEX.md`。
