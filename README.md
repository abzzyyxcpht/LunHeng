# DEMO-不爱吃冻梨队-论衡

## 一、项目公开源码仓库

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 Flagship v4 完整源码：原生桌面内置 WebView2 研究工作室、7 工具 ReAct 自主调查员、WorkSwarm 双轨协同蜂群与一票否决反事实矩阵、原稿沙盒试修复算工坊、自演进 A/B 回归门禁、逐点审稿回复信工坊、跨版本演进对比、12 步实测轨迹回放器、90 秒评委导览与 **6 类全满贯 Agentic Hub 跨领域资产**）。

## 二、项目简介

**论衡（LunHeng）** 是面向科研作者的投稿前双轨可信证据核查与修订智能体工作台。

- **轨道 A（确定性事实内核）**：基于导入的 Word、单/多文件 LaTeX ZIP、Markdown、文字 PDF 与逐行实验 CSV 执行可复算检查，输出精确到源文件、行号与表格单元格坐标的规则工单基线；规则工单状态严格由确定性复核决定，任何模型均无越权关闭入口。
- **轨道 B（openJiuwen 自主调查与双轨协同蜂群）**：在作者针对本次任务显式授权后，基于原生 `openjiuwen`（`ReActAgentEvolve` + `VerbatimEvidenceRail` + `ContextEngineConfig` + `LLMCallOperator`）与 `WorkSwarm`（`SwarmFlow`）完成多工具深度调查、4 角色盲审、逐字证据闸门拦截、一票否决交叉质询、WAL 零重复恢复与人机共治自演进。

## 三、核心创新与产品亮点

1. **双轨可信 Agent 架构（确定性权威基线 + 自主工具推理）**：
   - **轨道 A**：内存安全展开多文件 LaTeX 引用图（绝不执行 TeX 宏），覆盖数据完整性、统计复算、主张边界、引文登记、数值一致性 5 类规则与 SHA-256 链式审计。
   - **轨道 B**：原生 `ReActAgentEvolve` 挂载 **7 个 `LocalFunction` 核查工具**（含直接接入自 `academic-citation-connector` 的第 7 工具 `verify_citation_metadata`）。在真实开放论文 CASIMIR（arXiv:2403.00241）历史联网实测中，模型自主调用 6 类核心工具（7 次调用 / 24 步轨迹），精准识别 `large test (3,733)` 与 `small test (1,062)` 子集限定误报，并生成逐字校验通过的 Diff 补丁建议。
2. **框架级逐字证据护栏（`VerbatimEvidenceRail`）**：直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，在 `before_tool_call` / `after_tool_call` / `after_model_call` / `after_invoke` 全生命周期强制执行工具白名单、步数熔断、敏感凭据脱敏、逐字引文绑定（隔离 `span_unbound` 幻觉）与越权措辞告警。
3. **WorkSwarm 双轨协同蜂群 + 反事实一票否决矩阵 + 异构多厂商路由**：基于 `openjiuwen.agent_teams.workflow.engine.swarmflow` 实现 `map_parallel`（确定性基线）+ `parallel/agent`（4 角色盲审）→ 逐字证据闸门 → `verify(Reviewer(kind='verdict'))` **一票否决交叉质询（保留分歧，禁止多数决）** → `human()` WAL 暂停与 0 重复计算恢复 + `BudgetLedger` 令牌熔断；新增 **多数决 vs 一票否决反事实对照卡**、**4×N 盲审交叉投票热力矩阵** 与 **4 角色异构多厂商模型路由配置器**（DeepSeek / ModelArts / Qwen / MiniMax 分角色配置以降低同源模型偏见）。
4. **CI/CD 级 A/B 回归门禁护航的可审签自演进**：本机 SQLite WAL 沉淀领域误报限定词与核查口径并生成 Diff 提案；批准前可一键运行 **4 项离线确定性 A/B 回归门禁**（CASIMIR 限定词消歧增益 + QASPER 真实冲突不漏报 + 训练/测试数据泄漏不漏报 + `VerbatimEvidenceRail` 安全红线不退化，自动拦截宽松退化或越权注入提案并签发 SHA-256 门禁回执），经作者显式批准后由 `LLMCallOperator.set_parameter("system_prompt", ...)` 注入后续调查，支持随时一键回滚。
5. **原生桌面内置研究工作室 + Flagship Studio v4 全链路交互创新**：
   - **应用内原生切换**：通过自研 125 KB 零依赖 C++17 COM 宿主 `webview2_host.dll` 深度集成 Windows Edge WebView2，在 `论衡.exe` / `prototype.desktop_app` 左侧点击 **「研究工作室」**（或 `Ctrl+Shift+S` / `F6`）即可 **0ms 保态切换**进入完整 Flagship Studio v4，共享本机复审库、支持一键载入桌面当前稿件、快捷呼出审稿回复信工坊与明暗主题实时联动。
   - **Flagship Studio v4 交互矩阵**：Porcelain Ink / Obsidian Atelier 双主题（WCAG AA ≥ 4.5:1）、一键实稿快启、交互式五角色筛选条、智能原稿阅读器（仅看涉证段落 + 双向行内徽章 + 导出批注稿 `.md`）、**原稿内存沙盒试修复算与统一 `.patch` 导出**（0 模型调用验证修订消除冲突与零回归）、**逐点审稿回复信工坊**（中/英/LaTeX + `[E#]` 原稿锚点跳转）、**跨版本演进对比工作台**（多版本冲突收敛与源文件 SHA-256 追踪）、**90 秒交互式评委导览**、悬浮 ReAct 抽屉、五维核查雷达 + 2 跳聚焦证据图谱，以及集成 `VerbatimEvidenceRail` 攻防沙盒、`AcademicCitationConnector` 抗 SSRF 沙盒与 **12 步实测轨迹交互回放器**的「openJiuwen 生态中心」。

## 四、提交包目录结构与材料清单

| 路径 | 内容说明 | 状态 |
| --- | --- | --- |
| `README.md` | 公开仓库地址、项目总览、运行说明与诚实边界声明 | 已就绪 |
| `docs/architecture.md` | 双轨可信 Agent 总体架构、内置桌面宿主、接口设计与源码结构 | 已就绪 |
| `docs/technical_solution.md` | 核心技术实现、开放语料评测、历史联网实测与工程验收 | 已就绪 |
| `docs/deployment.md` | 环境依赖表、配置项表、多方式部署启动、评委体验路径与 FAQ | 已就绪 |
| `demo/demo_video.mp4` | 1080P 全流程实机演示视频（中文语音解说 + 同步字幕） | 已就绪（1920×1080，150.58 秒，H.264/AAC，完整解码通过） |
| `ecosystem/ecosystem_report.md` | openJiuwen 7 项核心能力使用（含前后对比）、**6 类全满贯 Hub 资产**与 2 组上游 CLA 已签 PR | 已就绪 |
| `presentation/defense.pptx` | 20 页决赛答辩 PPT（含桌面内置工作室、v4 沙盒试修/一票否决矩阵/A-B 演进门禁、6/6 全满贯资产与团队介绍） | 已就绪 |

## 五、快速体验与运行说明

详见 `docs/deployment.md`，以下为评委最简体验路径：

1. **Windows 免安装原生桌面 + 内置研究工作室（推荐）**：解压发行包运行 `论衡.exe`，点击左侧 **「研究工作室」**（或按 `Ctrl+Shift+S` / `F6`）即可在应用窗口内无缝体验完整双轨工作台与零密钥生态护栏沙盒。
2. **源码双环境启动（Windows 10/11 + Python 3.11–3.13）**：
   ```powershell
   git clone https://github.com/abzzyyxcpht/LunHeng
   cd LunHeng\demo
   .\setup.ps1
   .\start.ps1
   ```
   浏览器访问 `http://127.0.0.1:8770`；或运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 启动带内置研究工作室的原生桌面版。
3. **Docker Compose 启动**（需宿主机已安装 Docker Engine）：在 `demo/` 执行 `docker compose up --build`，浏览器打开 `http://127.0.0.1:8770`。
4. **核心功能零密钥 3 分钟体验**：首页一键点击 **QASPER 实稿冲突** / **CASIMIR 限定词** → 查看原稿双向定位、五维雷达与 2 跳证据图谱 → 进入 **openJiuwen 生态** 现场运行 `VerbatimEvidenceRail` 实时攻防沙盒 → 进入 **作者复核任务** 体验 WorkSwarm 双轨拓扑、逐字闸门、分歧保留与 WAL 恢复。

## 六、验证摘要与诚实边界

- **正式演示视频**：1920×1080，150.58 秒，H.264/AAC，完整解码通过。
- **30 分钟持续稳定性**：归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项。
- **回归测试**：源码内提供后端与发布工具的 unittest 回归入口。
- **历史联网运行记录**：源码 `demo/evidence/subproject_a/live_deepseek_e2e.json` 完整留存一次经 OpenCode Zen 网关调用 `deepseek-v4.1-flash` 的探活、自主调查、提示词演进与 WorkSwarm 蜂群实测结果；本版离线验收另用真实 QASPER/CASIMIR 源稿与离线角色夹具完成全流程回归。
- **社区贡献**：团队沉淀 **6 类全满贯零 UI 跨领域 Agentic Hub 资产**（完整覆盖官方指南全部 6 类：`Skill` / `Plugin` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`，均含离线自检报告与待上传 ZIP），并向 `openJiuwen-ai/agent-core` 提交 **2 组真实 Bug Fix Issue 与 PR**（`#3728/#3729`、`#3730/#3731`，均已完成 CLA 签署 `license/cla: SUCCESS` 并进入正式评审状态）。
- **诚实边界**：论衡不替代学术同行评审，不作录用/拒稿或学术不端裁决；同源模型多角色不等价于多位独立人类专家；不含任何未经实测的收益宣传。

## 七、团队介绍

**不爱吃冻梨队（科研赛道）**。团队聚焦科研论文投稿前真实质量痛点，独立完成论衡确定性事实内核、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、C++17 原生桌面内置 WebView2 工作室、Flagship Studio v2 前后端工程、5 类跨领域 Agentic Hub 生态资产沉淀及上游开源框架 Bug Fix 贡献，并对全部代码、实验记录与能力边界声明负责。
