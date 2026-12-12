# DEMO-不爱吃冻梨队-论衡

## 一、项目公开源码仓库

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 `LunHeng-20261212` 完整源码、双轨蜂群、ReAct 调查员、生态护栏攻防中心及 4 类 Agentic Hub 资产）。

## 二、项目简介

**论衡（LunHeng）** 是面向科研作者的投稿前自查工作台。轨道 A 根据导入的稿件和实验记录执行可复算检查。作者可以继续在本机定位证据，也可针对本次任务授权轨道 B 使用配置的模型调查工单、提出修订建议或开展多角色质询。规则工单的状态由规则复核决定。离线蜂群样例使用真实 WorkSwarm 引擎和本地角色夹具。

## 三、核心创新与产品亮点

1. **双轨可信 Agent 架构（可复算的规则基线 + 自主工具推理）**：
   - **轨道 A（确定性事实内核）**：支持 Word、单文件/多文件 LaTeX ZIP（安全内存展开 `\input/\include`）、Markdown、文字 PDF 与逐行实验 CSV，提供数据完整性、统计复算、主张边界、引文登记、数值一致性 5 类规则与 SHA-256 链式审计。
   - **轨道 B（openJiuwen 自主证据调查员）**：基于原生 `ReActAgentEvolve` 挂载 6 个 `LocalFunction` 核查工具，经真实 `deepseek-v4.1-flash` 端到端实测，在真实 CASIMIR 论文上自主调用全部 6 个工具（7 次调用 / 24 步轨迹），在该次运行中指出 `large test (3,733)` 与 `small test (1,062)` 子集规模限定误报，生成逐字 Diff 补丁建议。
2. **逐字证据护栏**：`VerbatimEvidenceRail` 继承 `AgentRail`，在工具调用前检查白名单与步数，记录工具和模型轨迹。调查结束后，系统把建议所引文字与指定段落逐字比对，将未命中的引文单列。规则识别到越权结案等措辞时会记录告警，模型没有修改规则工单的操作入口。
3. **WorkSwarm 双轨协同蜂群（Swarm Arena）**：基于 `openjiuwen.agent_teams.workflow.engine.swarmflow` 实现 `map_parallel`（确定性基线）+ `parallel/agent`（4 角色盲审）→ 逐字证据闸门 → `verify(Reviewer(kind='verdict'))` **一票否决交叉质询** → `human()` WAL 暂停/恢复 + `BudgetLedger` 令牌熔断。
4. **可审签经验库**：本机保存作者录入的经验，可在调查时检索。本机根据经验与已记录的调查统计生成提示词提案。批准后，`LLMCallOperator` 将新增指引加入同一数据目录后续稿件的调查提示词。作者可撤回该提案。
5. **现代科研工作台 Flagship Studio v2 UI/UX**：Porcelain Ink（瓷墨浅色）与 Obsidian Atelier（曜石深色）双主题（WCAG AA 对比度 + 键盘导航与可见焦点）、52px 毛玻璃吸顶命令栏、`Ctrl+K` 命令面板、**一键实稿快启场景卡**（QASPER 冲突/修复稿、CASIMIR 限定词、合成 CSV）、**交互式五角色筛选条**、**智能原稿阅读器**（仅看涉证段落 + 行内双向定位徽章 + 一键导出证据批注稿 `.md`）、悬浮 ReAct 调查抽屉、**WorkSwarm 双轨动态 SVG 拓扑画布**、2 跳悬停聚焦证据图谱、**SVG 环形 KPI + 五维核查雷达图**，以及内置**零密钥 `VerbatimEvidenceRail` 实时攻防演练沙盒**的「openJiuwen 生态中心」。

## 四、提交包目录结构

- `README.md`：项目公开仓库地址、核心能力与运行验证总览。
- `docs/architecture.md`：双轨可信 Agent 系统架构设计与执行链路。
- `docs/technical_solution.md`：核心模块、开放论文工程评测、历史联网运行记录与本版验收。
- `docs/deployment.md`：源码双环境启动、Windows 发行版、Docker Compose 配置及评委体验路径。
- `demo/demo_video.mp4`：1080P 实机全流程演示视频（含中文语音解说）。
- `ecosystem/ecosystem_report.md`：openJiuwen 7 项核心能力深度集成、4 大 Agentic Hub 生态资产与 2 组上游真实 Issue/PR 贡献说明。
- `presentation/defense.pptx`：决赛答辩 PPT。

## 五、快速体验与运行方式

详见 `docs/deployment.md`，Windows 评委可直接使用发行版，也可按以下方式从本版源码启动。
- **Docker Compose 配置**（需 Docker Engine，本轮未在本机运行）：进入仓库 `demo/` 执行 `docker compose up --build`，浏览器打开 `http://127.0.0.1:8770`（基础规则无需密钥，蜂群的离线样例明确标明角色输出来源）。
- **Windows 本地启动**：`demo/setup.ps1` 安装源码依赖，`demo/start.ps1` 启动浏览器工作台；原生桌面端可运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 或直接运行免安装 `LunHeng-Portable\论衡.exe`，点击左侧 **「研究工作室」**（或 `Ctrl+Shift+S` / `F6`）即可在应用窗口内随时切换内置研究工作室，无需跳转外部浏览器。
- **模型配置**：支持 OpenAI 兼容和 Anthropic 两种协议，并提供 ModelArts、DeepSeek、DashScope、MiniMax 等配置预设。本次交付沿用的历史联网记录来自 OpenCode Zen 网关。密钥可通过本机 Windows DPAPI 或 `LUNHENG_API_KEY` 提供。

## 六、验证摘要与诚实边界

- **正式演示视频**：1920×1080，147.23 秒，H.264/AAC，完整解码通过。
- **30 分钟持续稳定性**：归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项。
- **历史联网运行记录**：发行源码的 `demo/evidence/subproject_a/live_deepseek_e2e.json` 保留一次经 OpenCode Zen 网关调用 `deepseek-v4.1-flash` 的探活、调查、提示词演进及蜂群结果。本版 Chrome 验收另用 CASIMIR 原稿和离线角色夹具检验交互与 WAL 恢复。
- **社区贡献**：针对当时检出的 `develop` 提交，团队向 `openJiuwen-ai/agent-core` 提交两项 Issue 与两项修复 PR（`#3728/#3729`、`#3730/#3731`）。2026-12-12 核对时两项 PR 仍处于 open 状态。4 类 Agentic Hub 资产随发行源码提供自检记录与待上传包。
- **诚实边界**：论衡不替代同行评审，不作录用/拒稿或学术不端裁决；同源模型多角色不等价于多位独立人类专家；不含未经证实的真实作者收益声明。

## 七、团队介绍

**不爱吃冻梨队（科研方向）**。团队围绕科研论文投稿前真实痛点，独立完成论衡确定性核查内核、openJiuwen 双轨 Agent 与 WorkSwarm 深度集成、Flagship Studio 前后端工程、4 大跨领域生态资产沉淀及上游开源社区修复贡献，并对所有代码、实验数据与功能边界声明承担完整责任。
