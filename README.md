# DEMO-不爱吃冻梨队-论衡

## 一、项目公开源码仓库

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 **Flagship V6** 完整源码：科研证据智能引擎与 12 类节点交互知识图谱、8 类跨版本证据失效检测、12 工具能力注册表与运行中动态重规划自主 Agent（含 HITL 人工审批关口与执行预算账本）、15 案例冻结科研 Benchmark 与四模式定量对比工作台、多项目严格上下文隔离与审计时间线、可配置期刊/会议投稿模板 5 态差距分析与依赖行动计划、阅读器 Pro Max（多关键词、选中文本 5 快捷动作浮条、项目级段落批注）、桌面 WebView2 点击防闪烁根治、Prompt Injection 防御与 179 依赖 CycloneDX 1.5 SBOM，以及经独立洁净沙箱验真的 **6 类全满贯 Agentic Hub 跨领域资产**）。

## 二、项目简介

**论衡（LunHeng）** 是面向科研作者的 **AI 原生科研完整性核查、证据调查、论文修订与投稿准备工作台（AI-native Scientific Research Integrity & Submission Readiness Workspace）**。

- **轨道 A（确定性事实内核与证据智能引擎）**：对导入的 Word、单/多文件 LaTeX ZIP、Markdown、文字 PDF 与逐行实验 CSV 执行可复算核查，将每条主张拆解为 5 类显式证据桶（Direct / Indirect / Contradictory / Missing / Unverified）与 7 要素可解释可信度核验（缺证直标“证据不足，暂不能确认”），支持 8 类跨版本证据失效检测、12 类节点交互知识图谱与多刊物 5 态投稿差距分析；规则工单状态严格由确定性复核决定，任何模型均无越权关闭入口。
- **轨道 B（openJiuwen 自主动态重规划 Agent 与双轨协同蜂群）**：基于原生 `openjiuwen`（`ReActAgentEvolve` + `VerbatimEvidenceRail` + `ContextEngineConfig` + `LLMCallOperator`）、`WorkSwarm`（`SwarmFlow`）与 V6 声明式 12 工具能力注册中心，完成运行中动态重规划、HITL 敏感动作人工审批、硬预算熔断、故障 0 重复恢复、4 角色盲审、一票否决反事实证明与 4 项 A/B 回归门禁护航自演进。

## 三、核心创新与产品亮点（Flagship V6）

1. **科研证据智能引擎（Evidence Intelligence Engine）与跨版本失效检测（V6 核心创新）**：
   - **5 类证据桶与透明可解释可信度**：拒绝无依据的黑盒综合评分，每条主张均拆解 `Direct / Indirect / Contradictory / Missing / Unverified` 五桶证据及 7 项透明核验要素，证据不足时强制显式标注 **“证据不足，暂不能确认”**；模型候选严禁自动升级为确定性事实。
   - **12 类节点交互知识图谱**：按 `claim / evidence / counter_evidence / citation / figure / table / method / result / conclusion / issue / revision / reviewer_comment` 12 类节点组织真实数据（零虚构连线），支持多类型筛选、证据缺口高亮与点击直跳原文/工单。
   - **8 类跨版本证据失效检测**：修订论文后自动比对前后版本，精确识别 `claim_deleted`、`scope_changed`、`value_changed`、`table_or_figure_changed`、`citation_replaced`、`section_moved`、`locator_broken`、`rebuttal_stale` 并一键发起定向复核。
2. **自主执行与运行中动态重规划 Agent（V6 升级）**：
   - **12 工具能力注册中心（`tool_registry.py`）**：声明式管理输入/输出 Schema、前置条件、副作用、超时、幂等性、并行安全、重试策略与权限级别，以 Kahn 拓扑算法实时校验 DAG 无环。
   - **运行中动态重规划与 HITL 审批**：执行期间根据真实中间结果动态增补调查与人工审批节点并留存完整 `replan_history`；所有敏感动作强制暂停于 `awaiting_human` 等待作者显式决定；配备运行前预估范围（明确标注`预估值`）与实测消耗对照、硬预算熔断及可控故障 0 重复恢复。
3. **15 案例冻结科研 Benchmark 与四模式定量对照工作台（V6 新增）**：
   - 构建 100% 开放许可/团队原创 Apache-2.0 的 **15 案例冻结科研评测集**（覆盖摘要结论冲突、方法结果冲突、QASPER 实稿表文冲突、图表编号错误、引文错误、逐字幻觉、统计缺失、CASIMIR 限定词误报、复现缺口、无证主张、范围外推、跨版本失效、回复信错配、多问题依赖、畸形输入容错）。
   - 应用内可一键真实运行四模式横向对比（零外部模型调用）：**纯规则 V5 基线 F1 52.6% / FPR 50.0% → V5 一致性栈 F1 78.3% → V6 证据智能引擎 F1 100.0% / FPR 0.0% / 幻觉率 0.0% → V6 自主规划 Agent F1 87.0% / WAL 恢复 5/5 (100%)**，并诚实披露耗时差异与离线局限。
4. **多项目严格上下文隔离、可配置投稿模板与阅读器 Pro Max（V6 升级）**：
   - SQLite WAL 项目级隔离确保 Project A 的批注、时间线、自定义模板与任务绝不泄漏至 Project B；提供真实审计驱动的科研项目时间线。
   - 内置 `generic_preprint_v1`、`nature_portfolio_ref_v1`、`acl_arr_nlp_ref_v1` 参考模板（显式标注来源、版本与 `reference_guide` 权限，不冒充官方校验器）及项目级自定义模板，输出 **5 态差距分析**（已满足/未满足/部分满足/待核实/不适用）与 4 阶段依赖有序投稿行动计划（一键交由 V6 Agent 执行）。
   - **阅读器 Pro Max** 在大纲 TOC 与实时检索基础上，新增多关键词彩色高亮、阅读进度条、最近 6 条定位历史、专注阅读模式、项目级段落批注与**选中文本 5 快捷动作浮条**（建工单/查证据/发起一致性核查/加批注/复制带坐标引文）。
5. **桌面防闪烁根治、Prompt Injection 防御与供应链安全（V6 工程加固）**：
   - 根因修复 Windows 桌面点击闪烁：工具栏原地更新 `ttk` 样式（零组件销毁）、WebView2 激活态屏蔽 `WM_SETREDRAW`/`RDW_ERASE` 闪屏、宿主 HWND 启用 Win32 `WS_CLIPCHILDREN | WS_CLIPSIBLINGS`。
   - 新增双语 5 类 **Prompt Injection 防御层**（12 篇真实开放论文 1,498 段实测 0 误报，原文不可变包裹 `<untrusted_manuscript_data>`），生成 **179 依赖 CycloneDX 1.5 SBOM** 与 6/6 安全不变量自检回执（1,884 文件 0 密钥泄露）。
6. **openJiuwen 7 项深度集成 + WorkSwarm 一票否决 + 6/6 洁净沙箱 Hub 资产**：
   - 深度集成 Foundation LLM、`ReActAgentEvolve`（7 工具含引文连接器）、原生继承 `AgentRail` 的 `VerbatimEvidenceRail`、`ContextEngineConfig`、`LLMCallOperator`（含 4 项 A/B 回归门禁）、`Core Workflow` 与 `WorkSwarm SwarmFlow`（一票否决反事实矩阵、4×N 热力图、4 厂商异构路由与 WAL 0 重复恢复）；6 类全满贯 Hub ZIP 全部通过独立洁净沙箱实测验真。

## 四、提交包目录结构与材料清单

| 路径 | 内容说明 | 状态 |
| --- | --- | --- |
| `README.md` | 公开仓库地址、Flagship V6 总览、实测数据与诚实边界声明 | 已就绪 |
| `docs/architecture.md` | 双轨可信 Agent、V6 证据智能/动态重规划/多项目隔离架构与全量 API 速查 | 已就绪 |
| `docs/technical_solution.md` | 核心技术实现、15 案例冻结 Benchmark 对照、桌面根因修复、安全与长稳验收 | 已就绪 |
| `docs/deployment.md` | 环境依赖表、配置项表、多方式部署启动、评委体验路径与 FAQ | 已就绪 |
| `demo/demo_video.mp4` | 1080P 全流程实机演示视频（中文语音解说 + 同步字幕） | 已就绪（1920×1080，149.05 秒，H.264/AAC，完整解码通过） |
| `ecosystem/ecosystem_report.md` | openJiuwen 7 项核心能力使用（含前后对比）、6/6 洁净沙箱 Hub 资产与上游 PR 实时状态 | 已就绪 |
| `presentation/defense.pptx` | 24 页决赛答辩 PPT（完整覆盖 V1–V6 科研生产力闭环、15 案例评测、真实 30 分钟长稳与团队介绍） | 已就绪 |

## 五、快速体验与运行说明

详见 `docs/deployment.md`，以下为评委最简体验路径（全程 0 API 密钥）：

1. **Windows 免安装原生桌面 + 内置研究工作室（推荐）**：解压发行包运行 `论衡.exe`，点击左侧 **「研究工作室」**（或 `Ctrl+Shift+S` / `F6`）即可在应用窗口内 0ms 无闪烁体验完整 Flagship V6。
2. **源码双环境启动（Windows 10/11 + Python 3.11–3.13）**：
   ```powershell
   git clone https://github.com/abzzyyxcpht/LunHeng
   cd LunHeng\demo
   .\setup.ps1
   .\start.ps1
   ```
   浏览器访问 `http://127.0.0.1:8770`；或运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 启动带内置研究工作室的原生桌面版。
3. **离线 CLI 一键体检与安全/SBOM 生成**：
   ```powershell
   .\.venv\Scripts\python.exe -m prototype.cli readiness prototype\data\real_sources\qasper_repaired.zip --no-git
   .\.venv\Scripts\python.exe -B -X utf8 tools\generate_v6_sbom.py
   ```
4. **Docker Compose 启动**：在 `demo/` 执行 `docker compose up --build`，浏览器打开 `http://127.0.0.1:8770`。

## 六、验证摘要与诚实边界

- **正式演示视频**：1920×1080，149.05 秒，H.264/AAC，完整解码通过。
- **V6 30 分钟持续稳定性**：V6 最终集成版实测连续运行 1811.7 秒（2026-12-14T12:56:24.006860+00:00 至 2026-12-14T13:26:35.733629+00:00），663 轮全链路循环（8998 次真实 API 请求），错误 0 项，预热后内存 238.79→210.14 MB（-28.65 MB），句柄 265→281，便携版启停探针全通过且 0 残留子进程。
- **全量回归与多视口视觉验收**：源码内提供后端与发布工具的 unittest 回归入口。；V6 全量集成验证通过 **127/127 单元+集成+桌面+CLI/MCP+安全+设计测试**（含 V6 新增 47 项专项测试）、**26/26 Playwright 五视口（1920×1080 / 1440×900 / 1280×800 / 1024×768 / 390×844 明暗双主题）零溢出验收**、**6/6 独立洁净临时环境 Hub ZIP 验真**（`v5_clean_env_audit.json`）及 **179 依赖 CycloneDX 1.5 SBOM + 6/6 安全不变量零密钥审计**（`sbom_v6.json` / `security_scan_v6.json`）。
- **社区贡献实时状态**：6 类全满贯零 UI 跨领域 Agentic Hub 资产全部洁净沙箱 PASS，待人工登录 `agentichub.openjiuwen.com` 上传审核；向 `openJiuwen-ai/agent-core` 提交的 2 组真实 Bug Fix PR 中，`#3731`（`DefaultLogger` 可配置 `stderr` 流）保持 `OPEN`、`MERGEABLE`、`license/cla: SUCCESS`；`#3729`（Pydantic v2 迁移，12 月 11 日提交，已签 CLA 且 AI Review 零缺陷）因上游于 12 月 14 日合入同类镜像修复 `#3753` 转为 `DIRTY`，如实披露。
- **诚实边界**：论衡不替代学术同行评审，不作录用/拒稿、综合打分或学术不端裁决；同源模型多角色不等价于多位独立人类专家；不含任何未经实测的收益宣传。

## 七、团队介绍

**不爱吃冻梨队（科研赛道）**。团队聚焦科研论文投稿前真实生产力痛点，独立完成论衡确定性事实内核、V6 证据智能引擎与 15 案例冻结评测体系、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、12 工具动态重规划 Agent、多项目严格隔离与可配置投稿模板、C++17 原生桌面内置 WebView2 防闪烁工作室、6 类跨领域 Agentic Hub 资产与上游开源修复，并对全部代码、实验记录与能力边界声明负责。
