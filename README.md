# DEMO-不爱吃冻梨队-论衡

## 一、项目公开源码仓库

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 **Flagship V5** 完整源码：现代极简全栈设计系统与智能阅读器 Pro、多项目科研工作空间与 12 维投稿就绪中心、自主科研任务规划 DAG 与持久化恢复中心、科研一致性网络与修订影响传播地图、原生桌面内置 WebView2 研究工作室、7 工具 ReAct 自主调查员、WorkSwarm 双轨协同蜂群与一票否决反事实矩阵、原稿沙盒试修复算工坊、自演进 4 项 A/B 回归门禁、逐点审稿回复信工坊、跨版本演进对比、12 步实测轨迹回放器、90 秒评委导览及经独立洁净环境验真的 **6 类全满贯 Agentic Hub 跨领域资产**）。

## 二、项目简介

**论衡（LunHeng）** 是面向科研作者的下一代投稿前双轨可信证据核查、科研一致性分析与修订智能体工作平台。

- **轨道 A（确定性事实内核）**：基于导入的 Word、单/多文件 LaTeX ZIP、Markdown、文字 PDF 与逐行实验 CSV 执行可复算检查，输出精确到源文件、行号与表格单元格坐标的规则工单基线、12 维投稿就绪核验与科研一致性影响网络；规则工单状态严格由确定性复核决定，任何模型均无越权关闭入口。
- **轨道 B（openJiuwen 自主调查、任务规划与双轨协同蜂群）**：在作者针对本次任务显式授权后，基于原生 `openjiuwen`（`ReActAgentEvolve` + `VerbatimEvidenceRail` + `ContextEngineConfig` + `LLMCallOperator`）与 `WorkSwarm`（`SwarmFlow`）完成多工具深度调查、动态 8 工具任务规划 DAG 与 WAL 断点续跑、4 角色盲审、逐字证据闸门拦截、一票否决交叉质询与人机共治自演进。

## 三、核心创新与产品亮点（Flagship V5）

1. **双轨可信 Agent 架构（确定性权威基线 + 自主工具推理）**：
   - **轨道 A**：内存安全展开多文件 LaTeX 引用图（绝不执行 TeX 宏），覆盖数据完整性、统计复算、主张边界、引文登记、数值一致性 5 类规则、12 维投稿前就绪核验与 SHA-256 链式审计。
   - **轨道 B**：原生 `ReActAgentEvolve` 挂载 **7 个 `LocalFunction` 核查工具**（含直接接入自 `academic-citation-connector` 的第 7 工具 `verify_citation_metadata`）。在真实开放论文 CASIMIR（arXiv:2403.00241）历史联网实测中，模型自主调用 6 类核心工具（7 次调用 / 24 步轨迹），精准识别 `large test (3,733)` 与 `small test (1,062)` 子集限定误报，并生成逐字校验通过的 Diff 补丁建议。
2. **自主科研任务规划智能体（DAG）+ SQLite WAL 持久化恢复 + `Ctrl+K` 自然语言路由（V5 新增）**：
   - 支持自然语言科研任务目标动态拆解为依赖有序的 8 工具执行 DAG（覆盖确定性核查、事实复算、12 维投稿就绪、科研一致性网络、反证检索、引文核验、审稿回复与版本对比），每步独立写入 SQLite WAL 检查点，支持随时暂停、**0 重复计算断点续跑**、失败重试、任务取消与结构化 Markdown 报告导出；并在 `Ctrl+K` 全局命令面板集成中英文自然语言意图路由。
3. **科研一致性网络、主张—证据—反证矩阵与修订影响传播地图（V5 新增）**：
   - 自动按论文真实章节结构拆解全文，零虚构连线构建 **规则工单 → 表格/主张 → 结构章节** 可追溯影响传播 SVG，直观回答“修改一处将牵连哪些章节、表格和结论”并一键跳转原稿或沙盒试修；同步提供可筛选主张矩阵（显式区分 `确定性事实` 与 `结构启发式`）、图表悬空/未引用交叉体检与 8 维方法可复现性清单（未检出明确不直接判错）。
4. **多项目科研工作空间、12 维投稿就绪中心与 CLI `readiness`（V5 新增）**：
   - 升级 SQLite WAL 多项目工作区（创建/置顶/归档/自定义核对清单/会话绑定），并在首页提供 12 维确定性投稿就绪评估（样本量、表文一致性、统计复算、图表编号、引文、复现细节、数据/代码、伦理/IRB、利益冲突、作者贡献、待办闭环，**坚持不捏造无依据综合分**），并同步提供零密钥离线 CLI `readiness` 子命令与原稿一键导出。
5. **框架级逐字证据护栏（`VerbatimEvidenceRail`）与 WorkSwarm 一票否决反事实矩阵**：
   - 直接继承 `openjiuwen.core.single_agent.rail.AgentRail`，全生命周期强制执行工具白名单、步数熔断、凭据脱敏、逐字引文绑定（隔离 `span_unbound` 幻觉）与越权措辞告警。
   - 基于 `WorkSwarm SwarmFlow` 实现 `map_parallel` + 4 角色盲审 → 逐字闸门 → `verify(Reviewer(kind='verdict'))` **一票否决交叉质询（保留分歧，禁止多数决）** → `human()` WAL 零重复恢复 + `BudgetLedger` 熔断，配备 **多数决 vs 一票否决反事实对照卡**、**4×N 盲审投票热力矩阵** 与 **4 角色异构多厂商模型路由配置器**。
6. **CI/CD 级 A/B 回归门禁护航的可审签自演进**：
   - 本机 SQLite WAL 沉淀领域误报限定词并生成 Diff 提案；批准前运行 **4 项离线确定性 A/B 回归门禁**（自动拦截宽松退化或越权注入提案并签发 SHA-256 门禁回执），经作者显式批准后由 `LLMCallOperator.set_parameter("system_prompt", ...)` 注入后续调查，支持随时一键回滚。
7. **V5 现代极简设计系统、阅读器 Pro 与原生桌面内置 WebView2 研究工作室**：
   - **视觉全面现代极简化**：彻底淘汰传统泛黄/旧纸面与臃肿胶囊堆叠，建立对标顶级软件的冷色调中性色体系（Light `#f7f8fa`/`#ffffff`/`#0f172a` 与 Dark `#090d12`/`#10151c`/`#f1f5f9`，WCAG AA ≥ 5.12:1 / 6.76:1），统一单色线框 SVG 图标，同步升级桌面端配色；**智能阅读器 Pro** 新增章节大纲 TOC（含工单密度点）、全文实时检索（Enter/Shift+Enter 跳转）与逐字引文一键复制。
   - **应用内原生 0ms 切换**：自研 125 KB 零依赖 C++17 COM 宿主 `webview2_host.dll` 将完整 Flagship Studio V5 深度嵌入 `论衡.exe`（`Ctrl+Shift+S` / `F6` 0ms 保态切换 + 明暗主题联动），协同原稿内存沙盒试修复算与 `.patch` 导出、逐点审稿回复信工坊、跨版本演进对比、90 秒交互式评委导览、护栏攻防沙盒与 12 步实测轨迹回放器形成完整科研工作闭环。

## 四、提交包目录结构与材料清单

| 路径 | 内容说明 | 状态 |
| --- | --- | --- |
| `README.md` | 公开仓库地址、Flagship V5 总览、运行说明与诚实边界声明 | 已就绪 |
| `docs/architecture.md` | 双轨可信 Agent、V5 规划 DAG/一致性网络/多项目架构、内置桌面宿主与接口总览 | 已就绪 |
| `docs/technical_solution.md` | 核心技术实现、开放语料评测、历史联网实测与全链路工程验收 | 已就绪 |
| `docs/deployment.md` | 环境依赖表、配置项表、多方式部署启动、评委体验路径与 FAQ | 已就绪 |
| `demo/demo_video.mp4` | 1080P 全流程实机演示视频（中文语音解说 + 同步字幕） | 已就绪（1920×1080，149.41 秒，H.264/AAC，完整解码通过） |
| `ecosystem/ecosystem_report.md` | openJiuwen 7 项核心能力使用（含前后对比）、**6 类全满贯洁净环境验真 Hub 资产**与 2 组上游 CLA 已签 PR | 已就绪 |
| `presentation/defense.pptx` | 22 页决赛答辩 PPT（含 Flagship V5 现代极简/阅读器 Pro/12 维就绪、自主任务规划 DAG/科研一致性网络、6/6 全满贯资产与团队介绍） | 已就绪 |

## 五、快速体验与运行说明

详见 `docs/deployment.md`，以下为评委最简体验路径：

1. **Windows 免安装原生桌面 + 内置研究工作室（推荐）**：解压发行包运行 `论衡.exe`，点击左侧 **「研究工作室」**（或按 `Ctrl+Shift+S` / `F6`）即可在应用窗口内无缝体验完整 Flagship Studio V5 与零密钥生态护栏沙盒。
2. **源码双环境启动（Windows 10/11 + Python 3.11–3.13）**：
   ```powershell
   git clone https://github.com/abzzyyxcpht/LunHeng
   cd LunHeng\demo
   .\setup.ps1
   .\start.ps1
   ```
   浏览器访问 `http://127.0.0.1:8770`；或运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 启动带内置研究工作室的原生桌面版。
3. **离线 CLI 一键投稿就绪体检**：
   ```powershell
   .\.venv\Scripts\python.exe -m prototype.cli readiness prototype\data\real_sources\qasper_repaired.zip --no-git
   ```
4. **Docker Compose 启动**（需宿主机已安装 Docker Engine）：在 `demo/` 执行 `docker compose up --build`，浏览器打开 `http://127.0.0.1:8770`。
5. **核心功能零密钥 3 分钟体验**：首页一键点击 **QASPER 实稿冲突** / **CASIMIR 限定词** → 在阅读器 Pro 体验大纲 TOC 与全文检索、查看 **12 维投稿就绪中心** → 进入 **证据图谱** 体验 **V5 科研一致性网络与影响传播地图** → 进入 **作者复核任务** 运行 **自主科研任务规划 DAG** 与 WorkSwarm 一票否决反事实矩阵 → 进入 **openJiuwen 生态** 现场运行 `VerbatimEvidenceRail` 攻防沙盒与 12 步实测轨迹回放器。

## 六、验证摘要与诚实边界

- **正式演示视频**：1920×1080，149.41 秒，H.264/AAC，完整解码通过。
- **30 分钟持续稳定性**：归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项。
- **回归测试与多视口视觉验收**：源码内提供后端与发布工具的 unittest 回归入口。；另完成 V5 集成专项回归 **136/136 后端+V5+CLI+MCP+设计系统测试**、**3/3 原生桌面集成测试**、**22/22 Playwright 多视口（1920×1080 / 1440×900 / 1280×800 / 1024×768 / 390×844 明暗双主题）零溢出验收** 及 **6/6 独立洁净临时环境 Hub ZIP 解压验真**（`demo/evidence/ecosystem/v5_clean_env_audit.json`）。
- **历史联网运行记录**：源码 `demo/evidence/subproject_a/live_deepseek_e2e.json` 完整留存一次经 OpenCode Zen 网关调用 `deepseek-v4.1-flash` 的探活、自主调查、提示词演进与 WorkSwarm 蜂群实测结果；本版离线验收另用真实 QASPER/CASIMIR 源稿与离线角色夹具完成全流程回归。
- **社区贡献**：团队沉淀 **6 类全满贯零 UI 跨领域 Agentic Hub 资产**（完整覆盖官方指南全部 6 类：`Skill` / `Plugin` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`，均通过独立洁净沙箱实测验真，0 密钥泄露），并向 `openJiuwen-ai/agent-core` 提交 **2 组真实 Bug Fix Issue 与 PR**（`#3728/#3729`、`#3730/#3731`，均已完成 CLA 签署 `license/cla: SUCCESS`、通过 7/7 静态合规与代码门禁并进入正式评审状态）。
- **诚实边界**：论衡不替代学术同行评审，不作录用/拒稿、综合打分或学术不端裁决；同源模型多角色不等价于多位独立人类专家；不含任何未经实测的收益宣传。

## 七、团队介绍

**不爱吃冻梨队（科研赛道）**。团队聚焦科研论文投稿前真实质量痛点，独立完成论衡确定性事实内核、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、V5 自主科研任务规划 DAG、科研一致性网络与多项目投稿就绪体系、C++17 原生桌面内置 WebView2 工作室、Flagship V5 现代极简前后端工程、6 类跨领域 Agentic Hub 生态资产沉淀及上游开源框架 Bug Fix 贡献，并对全部代码、实验记录与能力边界声明负责。
