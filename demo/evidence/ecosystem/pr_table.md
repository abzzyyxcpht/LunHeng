| 上游仓库与 PR | 状态（实时核验） | 与论衡工程链路的真实关系 | 链接 |
|---|---|---|---|
| `openJiuwen-ai/agent-core` PR `#4129` | **已合并（Merged · CI 全绿）** | 原创通用 ToolBudgetAuditRail 已正式合入 agent-core 上游主干，对应 Issue #4128 已关闭（completed） | https://github.com/openJiuwen-ai/agent-core/pull/4129 |
| `openJiuwen-ai/agent-core` PR `#3731` | **CI 全绿（待审）** | 源于本作品 stdio MCP / JSON-IPC 被 stdout 日志污染的真实踩坑，为 DefaultLogger 增加 stderr 配置（关联 Issue #3730，status/ACCEPTED） | https://github.com/openJiuwen-ai/agent-core/pull/3731 |
| `openJiuwen-ai/jiuwenswarm` PR `#16395` | **CI 全绿（待审）** | 源于长任务 SwarmFlow 人工关口联调：修复 CLI 把 human 回复错误发往普通聊天通道，已按评审意见补全上下文与告警 | https://github.com/openJiuwen-ai/jiuwenswarm/pull/16395 |
| `openJiuwen-ai/skillhub` PR `#361` | **CI 全绿（待审）** | 源于 Hub Skill 打包踩坑：修复 Python 安全扫描将正则/方法调用（如 model.eval()）误判为危险调用的 AST 检测（关联 Issue #360） | https://github.com/openJiuwen-ai/skillhub/pull/361 |
