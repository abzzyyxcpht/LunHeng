# 论衡（LunHeng）部署与评委体验说明（Flagship V5）

## 1. 项目简介

本说明对应 `LunHeng` 决赛 **Flagship V5** 发布版本，个人公开源码仓库为 https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，包含双轨内核、Flagship Studio V5 现代极简工作台与阅读器 Pro、多项目空间与 12 维投稿就绪中心、自主科研任务规划 DAG、科研一致性影响网络、Windows 原生内置 WebView2 研究工作室、**6 类全满贯洁净环境验真 Agentic Hub 资产**与 Docker 配置）。

---

## 2. 环境依赖与版本要求

| 组件 | 推荐版本 / 要求 | 说明 |
| --- | --- | --- |
| 操作系统 | Windows 10/11 x64（主要验收环境）；Linux/macOS（支持源码 Web 与 Docker） | Windows 10/11 默认内置 Microsoft Edge WebView2 Runtime，可零额外安装体验原生桌面内置研究工作室 |
| Python（应用主环境 `.venv`） | Python 3.11 – 3.13（推荐 3.12） | 运行确定性内核、V5 规划/一致性/项目引擎、Web/桌面端、`openjiuwen 0.1.19.post2`、`fastmcp` |
| Python（蜂群隔离环境 `.workswarm-venv`） | Python 3.11 – 3.13 | 运行 `workswarm 0.2.7` + `openjiuwen 0.1.19`，由 `setup.ps1` 自动隔离安装 |
| 浏览器 | Chrome / Edge 最新版 | 访问 Web 工作台 `http://127.0.0.1:8770` |
| Docker（可选） | Docker Engine 24+ 与 Compose v2 | 仅在使用容器方式部署时需要 |

---

## 3. 配置项与外部服务说明

所有基础规则核查、一键实稿快启、12 维投稿就绪评估、自主任务规划 DAG 离线执行、科研一致性影响网络、`VerbatimEvidenceRail` 护栏攻防沙盒及 WorkSwarm 离线角色演练均 **零 API 密钥、完全离线可运行**。如需体验实时联网调查与真模型蜂群，可按需配置：

| 配置项 / 位置 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `demo/config/model.json` | 否 | 内置公开预设 | 提供 ModelArts、DeepSeek、DashScope、MiniMax 等公开端点与协议预设（OpenAI 兼容 / Anthropic） |
| `LUNHENG_API_KEY`（环境变量）或界面录入 | 仅联网模式 | 无 | 界面录入的密钥仅经 Windows DPAPI 加密存至 `%LOCALAPPDATA%\LunHeng\api.key`，绝不写入仓库或日志 |
| `LUNHENG_DATA_DIR` | 否 | `demo/.local/` | 本地 SQLite WAL 数据库（项目空间、任务规划检查点、会话历史、经验库与 WAL 日志）存储目录 |
| `OPENJIUWEN_LOG_STREAM` | 否 | `stderr`（MCP 场景） | 控制日志输出流避免污染 stdio JSON-RPC（对应团队上游 PR #3731） |
| `-Port`（`start.ps1` 参数） | 否 | `8770` | 仅监听本机回环 `127.0.0.1`，端口占用时可指定如 `-Port 8771` |

---

## 4. 部署与启动步骤

### 方式一：Windows 免安装发行版（含原生内置研究工作室，最推荐）
1. 将免安装 ZIP 解压至任意独立英文/中文目录，双击运行 `论衡.exe`。
2. 在原生桌面端左侧导航栏点击 **「研究工作室」**（或按快捷键 `Ctrl+Shift+S` / `F6`），即可在**应用窗口内部** 0ms 保态切换进入完整 Flagship Studio V5（基于 `webview2_host.dll` + 系统 Edge WebView2 嵌入，共享本地复审库、支持一键同步桌面当前稿件与 V5 明暗主题，顶部亦保留「浏览器 ↗」外部弹出入口）。
3. 退出桌面应用时自动安全停止本地回环服务与内置引擎，无后台残留。

### 方式二：源码双环境一键部署（Windows PowerShell）
```powershell
git clone https://github.com/abzzyyxcpht/LunHeng
cd LunHeng\demo
.\setup.ps1
.\start.ps1
```
- 启动后浏览器访问 `http://127.0.0.1:8770`（支持 `.\start.ps1 -Port 8771` 自定义端口）；
- 源码启动原生桌面内置工作室：`.\.venv\Scripts\python.exe -m prototype.desktop_app`。

### 方式三：Docker Compose 部署
在具备 Docker Engine 与 Compose 的宿主机上，进入 `demo/` 执行：
```sh
docker compose up --build
```
服务映射至宿主机 `127.0.0.1:8770`，数据卷持久化挂载于 `/app/.local`；停止执行 `docker compose down`。

---

## 5. 评委核心功能体验路径与预设示例数据

仓库内置 8 篇开放许可真实论文工程（`demo/prototype/data/real_sources/`）与一键实稿快启入口，推荐按以下 6 步体验（全程 0 密钥、约 3–4 分钟）：

1. **V5 现代极简首页、12 维投稿就绪中心与 90 秒评委导览**：打开首页点击 **「⚡ QASPER 实稿冲突」**（或点击右上角 **「评委导览」**），在 **「投稿前准备」** 下方直接查看 **12 维确定性投稿就绪中心**（每项直跳原文证据、支持导出 Markdown 清单），也可按 `Ctrl+K` 输入中文自然语言指令（如“查看影响地图”或“检查投稿准备”）体验自然语言意图路由。
2. **智能阅读器 Pro、原稿沙盒试修与审稿回复信工坊**：进入 **「证据预审」**，使用阅读器 Pro 的 **章节大纲 TOC**（带工单密度点）与 **全文实时检索** 快速穿梭原文；点击 **「沙盒试修」** 在内存中即时试改冲突数值并运行确定性复算、导出标准 `.patch`，点击 **「审稿回复信」** 一键生成带 `[E#]` 可点击锚点的中/英/LaTeX 逐点回复草稿。
3. **V5 科研一致性网络与修订影响传播地图**：进入 **「证据图谱」** 滚动查看 **V5 科研一致性网络**，点击左侧任意规则工单即可在 SVG 影响传播图中高亮受牵连的表格、关键主张与论文章节并一键跳转原稿或沙盒试修；切换子标签体验 **主张—证据—反证矩阵**、**图表交叉引用体检** 与 **8 维方法可复现性清单**。
4. **V5 自主科研任务规划 DAG 与 WorkSwarm 一票否决反事实矩阵**：进入 **「作者复核任务」**，先在上方 **自主科研任务规划中心** 输入任务目标（或选择预设）生成动态 8 工具 DAG，可演示中途暂停 → **0 重复计算断点续跑** 与 Markdown 报告导出；下方体验 WorkSwarm 双轨蜂群、WAL 恢复、**多数决 vs 一票否决反事实矩阵**、4×N 投票热力图与 4 厂商异构角色路由。
5. **零密钥护栏攻防、抗 SSRF 连接器沙盒、12 步实测轨迹回放与 A/B 门禁**：进入 **「openJiuwen 生态」** 依次体验 `VerbatimEvidenceRail` 实时攻防沙盒、`AcademicCitationConnector` 抗 SSRF 沙盒与 **12 步实测 `deepseek-v4.1-flash` 轨迹交互回放器**；在 **「显示设置」** 运行 **4 项离线自演进 A/B 回归门禁**，在 **「复审记录」** 管理多项目工作区并一键对比 QASPER 初稿 vs 修复稿 SHA-256 演进。
6. **离线 CLI 体检与报告导出**：
   ```powershell
   .\.venv\Scripts\python.exe -m prototype.cli readiness prototype\data\real_sources\qasper_repaired.zip --no-git
   .\.venv\Scripts\python.exe -m prototype.cli report audit.json --html author-report.html
   ```

---

## 6. 主要 HTTP API 速查

| 方法与路径 | 功能说明 |
| --- | --- |
| `GET /api/health`、`GET /api/fixtures`、`POST /api/load-fixture` | 本地健康状态探测；查询与一键载入内置真实论文/合成示例夹具 |
| `POST /api/import` / `POST /api/review` / `POST /api/recheck-changes` | 导入多格式源稿、运行确定性预审与修订定向复核 |
| `GET/POST /api/projects`、`POST /api/projects/update\|link\|unlink\|checklist`、`POST /api/submission-readiness` | **V5**：多项目 SQLite WAL 工作区管理与 12 维确定性投稿就绪评估 |
| `GET /api/agent/tasks`、`POST /api/agent/plan\|plan-execute\|tasks/resume\|tasks/cancel`、`POST /api/agent/command-route` | **V5**：自主科研任务规划 8 工具 DAG、WAL 暂停/0 重复恢复、取消与 `Ctrl+K` 自然语言路由 |
| `POST /api/consistency-network` | **V5**：论文规范章节拆解、图表交叉引用审计、主张—证据—反证矩阵、影响传播地图与可复现性清单 |
| `POST /api/agent/investigate` / `POST /api/agentic-workflow/start\|respond` | 触发 `ReActAgentEvolve` + `VerbatimEvidenceRail` 证据调查；启动/恢复 WorkSwarm 双轨蜂群 |
| `GET /api/ecosystem-telemetry` / `POST /api/rail-sandbox` / `POST /api/connector-sandbox` | 查询 7 项 SDK + 6 类全满贯 Hub 资产状态，零密钥运行实时护栏攻防与连接器抗 SSRF 沙盒 |
| `POST /api/rebuttal-draft` / `GET /api/benchmark-telemetry` | 生成中/英/LaTeX 带 `[E#]` 锚点审稿回复信；查询 8 篇语料/30 分钟长稳/12 步实测轨迹遥测 |
| `POST /api/sandbox-patch-recheck` / `POST /api/swarm-debate-matrix` | 内存沙盒试修即时复算并生成 `.patch`；计算多数决 vs 一票否决反事实矩阵与 4×N 投票热力数据 |
| `POST /api/evolution/ab-evaluate` / `POST /api/sessions/compare` | 运行 4 项离线自演进 A/B 回归门禁；跨版本冲突收敛与源文件 SHA-256 演进对比 |

---

## 7. 稳定性、容错与常见问题（FAQ）

- **30 分钟持续稳定性**：归档 Windows 成品运行 1801.403 秒，两套隔离配置，707 轮，错误 0 项。系统对损坏 ZIP、路径穿越、非 UTF-8 文本、空输入、接口超时与工作区切稿迟到响应均具备原子容错保护，不会崩溃或污染当前稿件状态。
- **Q1：端口 `8770` 已被占用怎么办？**
  使用 `.\start.ps1 -Port 8771`（或启动参数 `--port 8771`）指定空闲端口即可。
- **Q2：不填写 API 密钥能完整体验哪些功能？**
  可完整体验全部多格式安全导入、5 类确定性复算、一键实稿快启、12 维投稿就绪中心、自主科研任务规划 DAG（含暂停/恢复）、科研一致性影响地图、沙盒试修与审稿回复信、`VerbatimEvidenceRail` 攻防沙盒、WorkSwarm 双轨离线演练与 WAL 恢复、A/B 回归门禁与经验提案审签。
- **Q3：为什么源码部署需要 `.venv` 和 `.workswarm-venv` 两套环境？**
  应用主链路依赖 `openjiuwen 0.1.19.post2` 的最新 `ReActAgentEvolve`/`AgentRail` 接口，而 `workswarm 0.2.7` 当前锁定 `openjiuwen 0.1.19`；双虚拟环境经 JSON IPC 隔离后互不冲突，且均由 `setup.ps1` 一键自动配置。
- **Q4：原生桌面内置研究工作室需要额外安装 Chrome 吗？**
  不需要。桌面端通过内置 `webview2_host.dll` 直接调用 Windows 10/11 系统自带的 Microsoft Edge WebView2 Runtime；即使极端旧系统缺少该组件，也会自动优雅提示并一键切换至外部浏览器打开。
