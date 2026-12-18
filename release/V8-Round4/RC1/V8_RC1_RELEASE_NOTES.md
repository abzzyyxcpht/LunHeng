# 《论衡 LunHeng》V8.0.0-rc.1 Release Notes

- **发布类型**：正式发布候选版本（Release Candidate 1 — 尚未打 GA 标签，待团队终审）
- **版本标识**：`v8.0.0-rc.1`
- **候选分支**：`release/v8.0.0-rc1`（基于 Round 4.1 认证提交 `c221eb04fd44966322ba5f97e1b870e3bf8cda8a`，源码零变动冻结）
- **冻结日期**：`2026-12-18`

---

## 本次 RC1 候选冻结核心成果

1. **零源码回退的严格发布冻结**：在不破坏 Round 4.1 已通过的 **112 套件 / 1,252 用例全绿**与 Windows 11 全套实机验收的前提下，形成独立可审计的 `V8_RC1_MANIFEST.json`、低资源执行策略、独立发布审计报告与 RC1 专属 `SHA256SUMS.txt`。
2. **PR `#3731` 上游 CI 失败根因法医澄清**：拉取华为云 OBS 上游 `unit_test_report.html`（run `4423`，共 `32,051` 项单测）证实日志补丁用例全部通过，唯一 `1/32,051` 失败为无关的 `agent_teams` 偶发恢复测试；且 PR `#3731` 当前已恢复 `mergeable_state: "clean"`、CLA 已签。
3. **完整的 openJiuwen 生态闭环材料与 FAQ Q40 实证披露**：提供 7 套 Agentic Hub 资产（6 大类齐全、洁净沙箱 7/7 PASS）逐项上传表与群内催审模板；实测披露核心原创源码 `197,903` LOC（原型 `116,282` + 零重框架原生前端 `48,499` + 构建工具 `33,122`）、逐字复制第三方业务代码 **`0` 行**，完全满足 FAQ Q40 规范。
4. **16 份决赛级 `Competition-Package/` 交付材料齐备**：一站式交付项目概览、技术架构、Agent 创新、openJiuwen 生态使用与贡献证明、部署与用户手册、安全隐私、Benchmark 与测试报告、已知限制、现场演示与 3 分钟视频脚本、答辩 PPT 大纲、15 个评委高频深挖 Q&A 手册与第三方许可清单。
5. **RC1 轻量独立端到端烟测 100% PASS**：单进程低优先级实测评委 10 步全流程、模型越权关单/审批双 HTTP 403、WAL 零重复恢复、WorkSwarm `0.2.7` 自动发现、6 工具 MCP 与 `ToolBudgetAuditRail` 4/4 pytest。

## 诚实透明的待人工完成项（绝不虚报）

- **在线异构多模型对照评测**：`Pending External API Credentials`（`0` 付费调用 / `$0.00` / 11 指标 `null`）。
- **真实科研人员 User Study V1**：`Pending User Study`（`0` 真实参与者；招募、伦理匿名化与 12 任务执行包已齐备）。
- **7 套 Agentic Hub 生态包线上发布**：`Pending Manual Upload`（本地沙箱 7/7 PASS，待本人登录上传并在赛事群催审）。
- **上游 PR 操作与远端推送**：`#3731` 建议评论重跑/催审、`#3729` 建议手动关闭、`ToolBudgetAuditRail` 待审阅后提交；RC1 分支仅本地提交，待团队审核后决定是否推送与打 GA 标签。
