# 《论衡 LunHeng》V8.0.0 Release Candidate 1（RC1）— 发布候选终审总报告

- **候选版本**：`8.0.0-rc.1`
- **候选分支**：`release/v8.0.0-rc1`（由 Round 4.1 认证提交 `c221eb04fd44966322ba5f97e1b870e3bf8cda8a` 切出，`demo/` 源码 **0 改动**）
- **冻结状态**：**`RELEASE_CANDIDATE_FROZEN_AWAITING_USER_REVIEW`**（未推送远端、未合并 `main`、未打 GA 标签）
- **终审建议**：**工程、测试、发行物、安全与竞赛材料侧已全部满足进入最终发布审核条件；建议团队审阅后按操作清单完成 7 套 Hub 资产人工上传与 PR `#3731` 催审，即可作为 V8.0.0 正式版候选推进**。

---

## 1. RC1 全维度审查摘要

| 审计模块 | 实测结论 | 核心证据文件 |
|---|---|---|
| **历史不可变基线保护** | **100% 完整未动**（V7 `76a39cdc` / `360/360` / 比赛 ZIP `51b74607...`；V8 R1/R2/R3 `35/35`；Round 4.1 `c221eb04` / `63/63` / `15/15`） | `V8_RC1_MANIFEST.json` |
| **低资源规范落实** | 启动可用内存 `4.20 GB`；全程单进程低优先级（`BELOW_NORMAL`），零并发重型回归、零重压 200 MB 包、零残留缓存 | `V8_RC1_RESOURCE_POLICY.md` |
| **独立发布前审计** | Windows 双发行包 SHA-256 逐字节一致；10 项科研可信度不变量全过；Benchmark V4 48 例与 4 份冻结 V3 完整复核 | `V8_RC1_INDEPENDENT_AUDIT.md` |
| **RC1 评委体验与端到端烟测** | 10 步评委离线全流程 **13/13 PASS**；WorkSwarm `0.2.7` 自动发现；6 MCP 工具 + CLI 就绪；6 标签现代中性色 UI 无闪烁审计全过 | `V8_RC1_EVALUATOR_EXPERIENCE_AUDIT.md`、`v8-rc1-verification-receipt.json` |
| **全量历史回归复用 + 新增测试** | 复用 Round 4.1 **112/112 套件 / 1,252/1,252 用例 PASS**（0 源码变更）+ 本轮新增 10 步烟测 + `ToolBudgetAuditRail` **4/4 PASS** | `V8_RC1_FINAL_TEST_REPORT.md` |
| **openJiuwen 生态与 FAQ Q40 合规** | 详列 Agent Core / `AgentRail` / `LocalFunction` / `SwarmFlow` / MCP 真实代码路径；原创核心 `197,903` LOC、逐字复制第三方业务代码 `0` 行 | `V8_RC1_OPENJIUWEN_ECOSYSTEM_REPORT.md` |
| **7 套 Agentic Hub 资产准备** | 7/7 ZIP CRC 与沙箱全通、0 泄露；诚实标定 **`Pending Manual Upload`**，附逐项上传表单与群内 `@钟智茵` 催审模板 | `V8_RC1_HUB_UPLOAD_GUIDE.md` |
| **上游 PR 实时核验与新补丁** | 今日实测 `#3731` 为 `mergeable_state: clean`、CLA 已签且 CI 唯一 `1/32,051` 失败系无关上游用例；`#3729` 已被 `#3753` 替代；`ToolBudgetAuditRail` 本地 4/4 通过待审 | `V8_RC1_UPSTREAM_CONTRIBUTION_DOSSIER.md` |
| **在线模型与 User Study 诚实边界** | 在线模型 **`Pending External API Credentials`**（`0` 调用 / `$0.00`）；用户研究 **`Pending User Study`**（`0` 参与者）；均附标准执行手册 | `V8_RC1_ONLINE_MODEL_EVALUATION_GUIDE.md`、`V8_RC1_USER_STUDY_EXECUTION_GUIDE.md` |
| **决赛级 16 份比赛交付包** | `Competition-Package/` 16 份文档全部完备（含 3 分钟视频脚本、PPT 大纲与 15 个评委深度问答手册） | `Competition-Package/` |
| **清理与校验清单** | 0 临时缓存、0 后台进程、RC1 专属 `SHA256SUMS.txt` 100% 自验通过 | `V8_RC1_CLEANUP_REPORT.md`、`SHA256SUMS.txt` |

---

## 2. RC1 完整交付目录索引 (`release/V8-Round4/RC1/`)

- `V8_RC1_FINAL_REPORT.md`（本报告）
- `V8_RC1_MANIFEST.json`
- `V8_RC1_INDEPENDENT_AUDIT.md`
- `V8_RC1_RESOURCE_POLICY.md`
- `V8_RC1_OPENJIUWEN_ECOSYSTEM_REPORT.md`
- `V8_RC1_HUB_UPLOAD_GUIDE.md`
- `V8_RC1_UPSTREAM_CONTRIBUTION_DOSSIER.md`
- `V8_RC1_EVALUATOR_EXPERIENCE_AUDIT.md`
- `V8_RC1_FINAL_TEST_REPORT.md`
- `V8_RC1_ONLINE_MODEL_EVALUATION_GUIDE.md`
- `V8_RC1_USER_STUDY_EXECUTION_GUIDE.md`
- `V8_RC1_CLEANUP_REPORT.md`
- `V8_RC1_RELEASE_NOTES.md`
- `V8_RC1_KNOWN_LIMITATIONS.md`
- `v8-rc1-verification-receipt.json` & `v8-rc1-upstream-live-snapshot.json`
- `Competition-Package/`（16 份比赛交付材料）
- `SHA256SUMS.txt`
