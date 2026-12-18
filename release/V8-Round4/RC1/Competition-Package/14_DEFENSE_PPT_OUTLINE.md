# 14｜《论衡 LunHeng》复赛 / 决赛答辩 PPT 内容大纲（12 页结构）

| 页码 | 页面主题 | 核心内容与必须展示的实测证据 |
|---:|---|---|
| **P01** | 封面｜《论衡 LunHeng》 | 副标题：基于 openJiuwen 的 AI 原生科研完整性与投稿准备工作台；团队：不爱吃冻梨队；版本：`V8.0.0-rc.1` |
| **P02** | 科研真实痛点与现有工具局限 | 投稿前数值/统计/引文/过度断言 4 大痛点；对比传统工具与普通聊天机器人（幻觉、无主权门禁、无长任务恢复） |
| **P03** | 产品定位与三大不可动摇铁律 | 双轨严格分离（Track A 零幻觉确定性 + Track B 受护栏语义智能体）· 人类作者绝对主权（HTTP 403）· 零密钥开箱即用 |
| **P04** | 系统总体架构与 openJiuwen 深度集成 | 架构图：Agent Core (`Workflow`/`AgentRail`/`LocalFunction`) + WorkSwarm (`SwarmFlow`) + FastMCP/Native MCP + 9 SQLite WAL |
| **P05** | 核心创新一：证据可信度与防幻觉体系 | `VerbatimEvidenceRail` 逐字回溯、多模态图表 5 级溯源（估算≠原始数据）、跨论文 5 级权限（不绕付费墙、摘要≠全文） |
| **P06** | 核心创新二：五大学科质量 V2 与五阶段独立反证 | 5 学科版本化规则包、A/B/C 统计认识论、动态专家 Kahn DAG、7 信号反伪独立性与禁止多数决抹平反证 |
| **P07** | 核心创新三：HyperAgent 9 态长期任务中心 | 9 态 SQLite WAL（真机强杀 PID `50912→77140` 恢复 `duplicate_executions=0`）、状态驱动主动跟进、项目隔离受治理经验 A/B 门禁 |
| **P08** | 产品体验与 10 步工作流闭环 | 6 标签现代中性色无闪烁 UI 实图（1440/768/390px 0px 溢出）+ 口头回复硬拦截 + 局部修订定向复核 |
| **P09** | 严苛工程认证与 Benchmark V4 反作弊审计 | 112/112 套件 **1,252/1,252 PASS (0 SKIP)**；Benchmark V4 **48/48**（V3 FPR `0.1429→0.0`，0 硬编码，4 份 V3 冻结 intact）；安全 **13/13**；35s 1,634 请求 0 错误 |
| **P10** | Windows 生产级双形态发行实测 | 便携 ZIP (`199.85 MB`) + NSIS (`180.02 MB`) 中文空格路径实机验证：程序目录 0 SQLite 写入、卸载 0 残留、9 DB 逐字节保留、重装无缝续接 |
| **P11** | openJiuwen 生态反哺与 FAQ Q40 原创合规 | 6 大类 7 套零 UI 生态包（沙箱 7/7 PASS，待人工上传）、PR `#3731` 法医证明 + `ToolBudgetAuditRail`（4/4 PASS）；核心原创 `197,903` LOC、逐字复制第三方业务代码 `0` 行 |
| **P12** | 诚实边界声明与未来展望（V9 方向） | 透明标定在线多模型（Pending Credentials）与 User Study V1（Pending Participants），绝不造假；展望实证研究、在线成本前沿与 Swarm Organization 融合 |
