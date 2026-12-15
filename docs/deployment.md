# 论衡（LunHeng）部署与评委体验说明（Flagship V7）

## 1. 项目简介

本说明对应 `LunHeng` 决赛 **Flagship V7** 发布版本，个人公开源码仓库为 https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，保留双轨内核、V6 证据智能与跨版本失效、动态重规划 Agent 与 HITL 控制台、15 案例核心 Benchmark、多项目隔离与刊物模板、阅读器 Pro Max、Windows 原生 WebView2 研究工作室及 6 类洁净沙箱验真 Agentic Hub 资产；并新增 V7 多模态图表核验、跨论文全文证据、深度科研质量审查、项目科研知识空间、四套冻结基准与 12 项本地安全不变量自检）。

---

## 2. 环境依赖与版本要求

| 组件 | 推荐版本 / 要求 | 说明 |
| --- | --- | --- |
| 操作系统 | Windows 10/11 x64（主要验收与发行环境）；Linux/macOS 仅保留源码 Web 与 Docker 的实验性运行方式 | 不提供 Linux/macOS 一键安装承诺；Windows 10/11 默认内置 Microsoft Edge WebView2 Runtime，可零额外安装体验防闪烁原生内置研究工作室 |
| Python（应用主环境 `.venv`） | Python 3.11 – 3.13（推荐 3.12） | 运行确定性内核、V6/V7 全套引擎、Web/桌面端、`openjiuwen 0.1.19.post2`、`fastmcp` |
| Python（蜂群隔离环境 `.workswarm-venv`） | Python 3.11 – 3.13 | 运行 `workswarm 0.2.7` + `openjiuwen 0.1.19`，由 `setup.ps1` 自动隔离安装 |
| 浏览器 | Chrome / Edge 最新版 | 访问 Web 工作台 `http://127.0.0.1:8770` |
| Docker（可选） | Docker Engine 24+ 与 Compose v2 | 仅在使用容器方式部署时需要 |

---

## 3. 配置项与外部服务说明

全部基础规则核查、V6 证据智能与跨版本失效检测、12 工具动态重规划（含 HITL 审批与预算控制）、15 案例冻结 Benchmark 四模式实测、V7 多模态图表与跨论文全文证据分析、深度科研质量审查、项目科研知识空间、四套冻结基准离线基线与 12 项安全不变量自检、多项目隔离与刊物模板差距分析、Prompt Injection 防御、`VerbatimEvidenceRail` 护栏攻防沙盒及 WorkSwarm 离线演练均 **零 API 密钥、完全离线可运行**。V7 的真实在线模型对照默认关闭，只有用户显式勾选外传授权且已配置密钥时才会发起请求；如需实时联网真模型调查，可按需配置：

| 配置项 / 位置 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `demo/config/model.json` | 否 | 内置公开预设 | 提供 ModelArts、DeepSeek、DashScope、MiniMax 等公开端点与协议预设（OpenAI 兼容 / Anthropic） |
| `LUNHENG_API_KEY`（环境变量）或界面录入 | 仅联网模式 | 无 | 界面录入密钥仅经 Windows DPAPI 加密存于 `%LOCALAPPDATA%\LunHeng\api.key`，绝不入仓或写日志 |
| `LUNHENG_DATA_DIR` | 否 | `demo/.local/` | 本地 SQLite WAL 数据库（项目隔离空间/批注/时间线、动态任务检查点、Benchmark 历史、经验库与 WAL） |
| `OPENJIUWEN_LOG_STREAM` | 否 | `stderr`（MCP 场景） | 控制日志输出流避免污染 stdio JSON-RPC（对应团队上游 PR `#3731`） |
| `-Port`（`start.ps1` 参数） | 否 | `8770` | 仅监听本机回环 `127.0.0.1`，端口占用时可指定如 `-Port 8771` |

---

## 4. 部署与启动步骤

### 方式一：Windows 免安装发行版（含防闪烁原生内置研究工作室，最推荐）
1. 将免安装发行包解压至任意独立目录，双击运行 `论衡.exe`。
2. 在原生桌面端左侧点击 **「研究工作室」**（或按 `Ctrl+Shift+S` / `F6`），即可在应用窗口内部 0ms 无闪烁切换进入完整 Flagship Studio（兼容 V6 工具栏与 V7 新面板，已根治工具栏重建与 `WM_ERASEBKGND` 闪屏，并可在便携运行时加载全部 16 项 V7 工具，其中包含 12 项 V6 工具）。
3. 退出桌面应用时自动优雅关闭本机回环服务与子进程，0 残留。

### 方式二：源码双环境一键部署（Windows PowerShell）
```powershell
git clone https://github.com/abzzyyxcpht/LunHeng
cd LunHeng\demo
.\setup.ps1
.\start.ps1
```
- 启动后浏览器访问 `http://127.0.0.1:8770`（支持 `.\start.ps1 -Port 8771`）；
- 源码启动原生桌面内置工作室：`.\.venv\Scripts\python.exe -m prototype.desktop_app`。

### 方式三：Docker Compose 部署
在具备 Docker Engine 与 Compose 的宿主机上，进入 `demo/` 执行：
```sh
docker compose up --build
```
服务映射至宿主机 `127.0.0.1:8770`，数据卷持久化挂载于 `/app/.local`；停止执行 `docker compose down`。

---

## 5. 评委 7 步零密钥深度体验路径（约 5 分钟）

1. **阅读器 Pro Max 与多关键词/选中浮条**：首页一键点击 **「⚡ QASPER 实稿冲突」**，在阅读器 Pro Max 使用大纲 TOC、多关键词搜索、专注阅读模式，并在正文中**拖拽选中一段文字**呼出 5 快捷动作浮条（建工单/查证据/发起一致性核查/加项目批注/复制带坐标引文），同时支持沙盒试修 `.patch` 与中/英/LaTeX 逐点审稿回复信。
2. **V6 科研证据智能引擎、12 类图谱与跨版本证据失效**：进入 **「证据图谱」** 滚动至 **V6 Evidence Intelligence Engine**，展开任意主张查看 5 类证据桶与 7 要素可信核验（缺证直标“证据不足，暂不能确认”）；切换至 **12 类节点知识图谱** 筛选证据缺口；切换至 **跨版本证据失效检测** 点击 **「一键演示 QASPER 修订证据失效对比」**。
3. **V6 自主动态重规划 Agent 与 HITL 人工审批关口**：进入 **「作者复核任务」** 顶部 **自主智能体控制台与动态重规划中心**，打开 **「工具能力注册表 (12)」**，点击 **「启动自主规划执行」**，观察运行中动态重规划轨迹、预估 vs 实测资源表与 **`需要作者人工确认（HITL）`** 审批卡，点击 **「批准继续」** 体验 0 重复计算续跑；下方同步体验 WorkSwarm 一票否决反事实矩阵与 WAL 恢复。
4. **V6 15 案例冻结科研 Benchmark 实时实测**：进入 **「openJiuwen 生态」**，体验 `VerbatimEvidenceRail` 实时攻防沙盒、`AcademicCitationConnector` 抗 SSRF 沙盒与 12 步实测轨迹回放后，滚动至下方 **「V6 真实可运行科研 Benchmark 工作台」** 点击 **「立即运行真实 15 案例 Benchmark」**，现场实测四模式 F1 / FPR / 幻觉率 / WAL 恢复率对比并导出 `.md` 报告。
5. **V6 多项目严格隔离、科研时间线与可配置投稿模板**：进入 **「质量总览」**，在顶部 **项目上下文条** 切换项目并展开真实科研时间线；下方在 **V6 刊物模板差距分析** 切换 `Nature 参考模板` / `ACL/ARR 参考模板` / 自定义模板，查看 5 态差距与 4 阶段行动计划，支持一键交由 V6 Agent 执行。
6. **V7 多模态图表、跨论文全文证据、深度质量与项目科研知识空间**：进入 **「证据图谱」** 使用 **V7 图表数值误差带核验** 分析当前 QASPER 稿件图表并切换 **跨论文核验**；进入 **「质量总览」** 运行 **深度科研质量审查** 并查看 **项目级科研知识空间**；进入 **「openJiuwen 生态」** 在四标签 **V7 基准与安全合规仪表盘** 中运行 15 例核心、12 例多模态或 12 例跨论文离线基准，并查看 12 项安全不变量审计。V7 图表提取值明确区分原始数据与图像估算，刻度未校准时只显示归一化相对位置。
7. **离线 CLI、洁净沙箱生态验真与 SBOM 安全自检**：
   ```powershell
   .\.venv\Scripts\python.exe -m prototype.cli readiness prototype\data\real_sources\qasper_repaired.zip --no-git
   .\.venv\Scripts\python.exe -B -X utf8 tools\verify_all_ecosystem_clean.py
   .\.venv\Scripts\python.exe -B -X utf8 tools\generate_v6_sbom.py
   .\.venv\Scripts\python.exe -B -X utf8 tools\generate_v7_security_and_sbom.py
   ```

---

## 6. 主要 HTTP API 速查（含 V6/V7 新增端点）

| 方法与路径 | 功能说明 |
| --- | --- |
| `POST /api/v6/evidence-intelligence` / `/evidence-invalidation` | **V6**：五类证据桶、7 要素可信度、12 类知识图谱；8 类跨版本证据失效检测与 QASPER 一键演示 |
| `GET /api/v6/tools`、`GET/POST /api/v6/agent/runs`、`POST /api/v6/agent/runs/resume\|replan\|cancel` | **V6**：12 工具声明式注册表、动态重规划执行、HITL 审批恢复、手动重规划与取消 |
| `GET /api/v6/benchmark/cases\|history`、`POST /api/v6/benchmark/run\|compare` | **V6**：15 案例冻结集元数据、实时四模式 Benchmark 执行、历史持久化与版本回归对比 |
| `GET /api/v6/project-context`、`GET/POST /api/v6/project-timeline`、`GET/POST/DELETE /api/v6/annotations` | **V6**：严格 `project_id` 隔离上下文、审计时间线与段落级批注 CRUD |
| `GET/POST /api/v6/venue-templates`、`POST /api/v6/venue-gap-analysis` | **V6**：参考/自定义期刊会议模板管理、5 态差距分析与 4 阶段依赖行动计划 |
| `GET /api/v6/security-audit`、`POST /api/v6/prompt-injection-scan` | **V6**：6 项安全不变量自检与外部论文双语 5 类 Prompt Injection 实时检测 |
| `GET /api/health`、`POST /api/load-fixture`、`/api/import`、`/api/review`、`/api/recheck-changes` | 本地健康探测、实稿快启、多格式安全导入、确定性预审与修订定向复核 |
| `POST /api/agent/investigate`、`/api/agentic-workflow/start\|respond`、`/api/evolution/ab-evaluate` | `ReActAgentEvolve` 深度调查、WorkSwarm 双轨蜂群 WAL 恢复与 4 项 A/B 回归门禁 |
| `POST /api/sandbox-patch-recheck`、`/api/swarm-debate-matrix`、`/api/sessions/compare`、`/api/rebuttal-draft` | 内存沙盒试修 `.patch`、反事实辩论矩阵、跨版本 SHA-256 演进对比与逐点审稿回复信 |
| `GET /api/ecosystem-telemetry`、`POST /api/rail-sandbox`、`/api/connector-sandbox` | 7 项 SDK + 6 类 Hub 资产遥测、实时护栏攻防与连接器抗 SSRF 沙盒 |
| `GET /api/v7/tools`、`GET /api/v7/security/audit` | **V7**：16 项工具注册表与 12 项多模态/跨论文安全不变量实测审计 |
| `POST /api/v7/figures/analyze`、`POST /api/v7/cross-paper/verify`、`POST /api/v7/deep-quality` | **V7**：多模态图表结构/数值误差带核验、跨论文全文证据核验与深度科研质量审查 |
| `GET /api/v7/project-space`、`POST /api/v7/project-space/memory\|assets\|cross-check` | **V7**：严格 `project_id` 隔离的科研知识空间；模型不得直接写入 `confirmed_fact` |
| `GET /api/v7/benchmark/suite`、`POST /api/v7/benchmark/run` | **V7**：核心/多模态/跨论文/多模型四套基准的离线确定性与显式授权在线对照 |

---

## 7. 稳定性、容错与常见问题（FAQ）

- **V6/V7 持续稳定性**：V7 最终集成版实测连续运行 1815.6 秒（2026-12-15T12:19:35.026028+00:00 至 2026-12-15T12:49:50.631625+00:00），350 轮全链路循环（5311 次真实 API 请求），错误 0 项，预热后内存 49.21→216.13 MB（+166.92 MB），句柄 172→280，便携版启停探针全通过且 0 残留子进程。系统对损坏 ZIP、路径穿越、非 UTF-8 文本、空输入、跨项目越权删除、Prompt Injection、接口超时与工作区切稿迟到响应均具备原子容错保护。
- **Q1：端口 `8770` 已被占用怎么办？**
  使用 `.\start.ps1 -Port 8771`（或启动参数 `--port 8771`）指定空闲端口即可。
- **Q2：不填写 API 密钥能完整体验哪些功能？**
  可 100% 离线完整体验全部 V1–V7 确定性核查、五桶证据智能与跨版本失效、12 工具动态重规划与 HITL 审批、15 案例冻结 Benchmark 四模式实测、V7 多模态图表与跨论文全文证据、深度质量审查、项目科研知识空间、四套离线基准与 12 项安全不变量自检、多项目隔离与刊物模板差距行动计划、阅读器 Pro Max、沙盒试修与审稿回复信、护栏/连接器沙盒与 WorkSwarm 离线 WAL 恢复；真实在线模型对照始终需要显式外传授权。
- **Q3：为什么源码部署需要 `.venv` 和 `.workswarm-venv` 两套环境？**
  应用主链路依赖 `openjiuwen 0.1.19.post2` 的最新 `ReActAgentEvolve`/`AgentRail` 接口，而 `workswarm 0.2.7` 当前锁定 `openjiuwen 0.1.19`；双虚拟环境经 JSON IPC 隔离互不冲突，由 `setup.ps1` 一键自动配置。
- **Q4：原生桌面内置研究工作室需要额外安装 Chrome 吗？**
  不需要。桌面端通过内置 `webview2_host.dll` 直接调用 Windows 10/11 系统自带 Microsoft Edge WebView2 Runtime，并已在 V6 启用 `WS_CLIPCHILDREN` 与工具栏原地更新消除点击闪烁。
