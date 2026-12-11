# DEMO-不爱吃冻梨队-论衡

## 一、项目仓库

个人公开源码仓库：{{REPOSITORY_URL}}。

## 二、项目简介

论衡是科研作者投稿前自查 Agent 工作台。它把稿件、实验记录、规则核查、作者修订和报告导出组织成可核对、可恢复、可复现的闭环。系统先复算确定性事实，再让作者根据真实证据处理工单，不用模型直接拍板。

## 三、核心功能

- Word、单文件 LaTeX、多文件 LaTeX ZIP、Markdown、文字 PDF 与实验 CSV。
- 数据划分、统计复算、结论范围、引文登记和数值一致性核查。
- 来源文件、行、表格单元格和逐字引文定位。
- openJiuwen Core 工作流、SwarmFlow 人工等待、重启恢复与定向复核。
- 作者报告、审计 JSON、CLI/CI、FastMCP 与桌面 MCP。
- 质量总览、三层证据图谱与稿件档案：所有指标由当前审查与已保存会话实时计算，口径随接口返回；报告同步输出只读质量摘要。
- 可独立复用的 `research-source-audit` Skill 及真实消费端自检。

## 四、提交包结构

- `docs/architecture.md`：系统架构与执行机制。
- `docs/technical_solution.md`：核心实现、真实语料和验证口径。
- `docs/deployment.md`：依赖、启动、核心场景和故障处理。
- `demo/demo_video.mp4`：至少 1080P 的实机核心流程演示。
- `ecosystem/ecosystem_report.md`：生态使用、资产和真实外部贡献状态。
- `presentation/defense.pptx`：10–25 页答辩材料。

## 五、运行说明

源码环境、Windows 本地部署附件和逐步操作见 `docs/deployment.md`。核心规则无需模型凭据；可选模型和外部检索需要单独授权。随仓库提供的示例均为合成数据或有明确许可的公开材料。

## 六、材料状态与边界

正式视频：{{VIDEO_RESULT}}。

30 分钟稳定性：{{SOAK_RESULT}}。

Agentic Hub 尚未发布，上游 issue/PR 尚未提交；本文不以本地路径冒充外部链接。论衡不作录用/拒稿或科学诚信结论，不宣称真实作者收益或保证获奖。

## 七、团队介绍

不爱吃冻梨队，科研方向。团队围绕投稿前自查场景完成论衡的规则内核、openJiuwen 工作流接入、桌面与 Web 交互、真实语料评测及可复用 Skill 封装，并对提交材料中的实验口径和功能边界负责。
