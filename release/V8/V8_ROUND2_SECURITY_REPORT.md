# 《论衡 LunHeng》V8.0 Next Generation — Round 2 安全、隐私与科研可信度审计报告

## 1. 核心安全与科研诚信硬不变量矩阵

本轮所有新增引擎、HTTP API、CLI 与前端工作台均通过实测验证以下 **12 项硬不变量**：

| 编号 | 硬不变量要求 | 代码强制机制 | 实测验证结果 |
|---|---|---|---|
| SEC-01 | 模型 / Agent / 系统永不可自动关闭工单 | `TicketWorkflowStoreV2.transition_ticket` 拦截非 `author` 向终态流转，抛出 `EpistemicPermissionError` → HTTP `403` | **PASS**（单测 + HTTP 集成 + Playwright 实测 `HTTP 403 / model_cannot_close_ticket`） |
| SEC-02 | 仅口头回复永不可关闭需证据核验工单 | `submit_revision_and_recheck` 与 `_real_recheck` 检测实质正文/证据变更，无变更强制流转 `Unresolved` | **PASS**（单测 + 13 步演示 + Playwright 实测 `Resolved=0`） |
| SEC-03 | 模型提出的候选规则永不可自动投入生产 | `QualityRuleStore.submit_candidate_rule` 强制 `status='candidate', enabled=0`；`approve_candidate_rule` 强制 `reviewer=='author'` 且 `regression_passed==True` | **PASS**（`reviewer='model'` 返回 HTTP `403`，未回归审批拒绝） |
| SEC-04 | 反伪独立性强制标识 | `audit_expert_independence_v2` 对同源证据、同模型后端或离线同规则共识强制输出 `独立性未充分确认` | **PASS**（16 例基准 3/3 专项 + UI 实测展示） |
| SEC-05 | 绝不采用简单多数投票覆盖分歧 | `adjudicate_expert_conflicts_v2` 恒置 `majority_vote_used=False`，保留 `disputed_preserved` 争议记录 | **PASS**（专家基准 9/9 + HTTP/UI 实测） |
| SEC-06 | 绝不预测期刊录用概率 | `evaluate_submission_readiness_v2` 恒置 `predicts_acceptance=False`, `acceptance_probability=None` | **PASS**（单测 + 13 步演示 + UI 质量驾驶舱实测） |
| SEC-07 | 绝不自动改写作者原文、绝不指控学术不端 | `scientific_quality_v2` 恒置 `auto_rewrite_applied=False`, `misconduct_claimed=False`；`expert_collaboration_v2` 拦截越权/造假定性表述 | **PASS**（单测 + HTTP 集成） |
| SEC-08 | 研究决策记忆严格项目隔离与隐私门禁 | SQLite `CHECK(external_training_allowed = 0)` + `CHECK(cross_project_sharing_allowed = 0)` + 严格 `WHERE project_id = ?` | **PASS**（跨项目查询 0 泄露；开启外部训练返回 HTTP `403`） |
| SEC-09 | 工单审计链不可篡改 | `ticket_audit_log` 配置 SQLite `BEFORE UPDATE / BEFORE DELETE` 触发器阻断历史改写 + SHA-256 链校验 | **PASS**（篡改尝试抛出数据库异常，链校验 `valid=True`） |
| SEC-10 | 离线默认零外网、零伪造 Token/费用 | 全部质量分析、专家协作与基准默认 `allow_live_model=False`、`allow_network=False`，离线 `actual_tokens=None`, `actual_cost_usd=None` | **PASS**（零外网出站，遥测全 `null`） |
| SEC-11 | 前端零 XSS 注入与本地回环防护 | `v8_workspace_v3.js` 所有用户输入与后端文本均经 `esc()` HTML 转义；`server.py` 严格校验本地 `Host` / `Origin` | **PASS**（保留 V7 12 项安全自检全部通过） |
| SEC-12 | V7.0.0 正式基线永久不可变 | 全部开发隔离在 `v8-worktree/` (`feature/v8-round2`)，未修改 `v7.0.0` Tag、`release/V7/` 或 V7 数据库 | **PASS**（V7 `SHA256SUMS.txt` 360/360 完好，比赛 ZIP 哈希一致） |

---

## 2. 既有 V7 / MCP 安全回归验证结果

- `prototype.tests.test_v7_security_compliance`: **全部通过**（多模态防恶意 SVG/炸弹、SSRF 白名单、Prompt Injection 隔离、SBOM、凭证脱敏均无退化）。
- `prototype.tests.test_mcp_service`: **全部通过**（`stdio` 服务进程自动剥离凭据环境变量、阻断外网仅放行回环、返回结果永不泄露密钥）。
- `prototype.tests.test_v8_open_research`: **全部通过**（离线默认零外网、禁止重定向与付费墙绕过、仅允许官方白名单开放科研域名）。
