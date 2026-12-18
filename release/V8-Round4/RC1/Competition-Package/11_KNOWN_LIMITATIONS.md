# 11｜《论衡 LunHeng》已知限制与透明边界

完整条款见 [`../V8_RC1_KNOWN_LIMITATIONS.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/RC1/V8_RC1_KNOWN_LIMITATIONS.md)。向评委诚实披露以下 6 项边界：

1. **异构多模型在线对照评测尚未执行（`Pending External API Credentials`）**：本机当前仅配置 1 个历史返回 HTTP 402 余额不足的供应商，未达 `>=2` 有余额供应商门槛；目前实测付费调用 `0` 次、费用 `$0.00`、11 项在线对比指标为 `null`（已完成 9/9 适配契约与 10/10 故障降级实测）。
2. **真实科研人员 User Study V1 尚未开展（`Pending User Study`）**：当前真实参与者 `0` 人；已完备招募、知情同意、12 项任务手册与匿名反馈模板，绝不以自动化测试冒充真实用户调研。
3. **7 套 Agentic Hub 生态资产待本人登录上传（`Pending Manual Upload`）**：7/7 ZIP 本地洁净沙箱全通，尚未线上发布（计划于复赛截止 `2026-12-27 23:59` 前完成人工上传并申请审核）。
4. **上游 PR 推进状态透明披露**：`agent-core` PR `#3731` 已签 CLA 且今日实测 `mergeable_state: clean`，其唯一 `1/32,051` CI 单测失败已法医证伪为上游无关 `agent_teams` 偶发用例；PR `#3729` 已被合入 `#3753` 替代建议关闭；`ToolBudgetAuditRail` 处于本地审阅态待作者推送。
5. **技术固有边界**：48 例离线基准不代表开放世界 100% 准确率；光栅图表反推数值属估算层级而非原始实验数据；无在线模型时对高度隐晦语义冲突诚实标记 `证据不足`。
6. **部署边界**：原生安装包面向 Windows 10/11 x64（未购 EV 代码签名，附 SHA-256 校验）；默认监听 `127.0.0.1` 单用户安全模型；macOS/Linux 通过源码/CLI/MCP 运行。
