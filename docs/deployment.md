# 论衡 · 部署与评委体验说明

本说明对应 `LunHeng-20261212`。个人公开源码仓库为 https://github.com/abzzyyxcpht/LunHeng（已同步本版完整源码、Studio v2 前端、生态资产与 Docker 配置）。首次安装 Python 依赖需要联网。

## Windows 10/11 x64

如使用发行包，将免安装 ZIP 解压到一个独立目录，运行 `论衡.exe`。点击桌面左侧 **「研究工作室」**（或按 `Ctrl+Shift+S` / `F6`）即可在**应用窗口内部**直接切换进入内置研究工作室（基于原生 Windows Edge WebView2 嵌入，与原生视图共享同一份本地复审库、支持一键同步当前桌面稿件与明暗主题，并保留顶部「浏览器 ↗」外部弹出入口）。工作室仅监听本机回环地址；退出桌面窗口时自动安全关闭内置引擎与本地服务。Windows 包内使用独立的 SwarmFlow 引擎执行流程，源码双环境部署另安装完整的 WorkSwarm 发行版。

如使用源码，安装 Python 3.11–3.13 后，在源码根目录使用 PowerShell 执行：

```powershell
cd demo
.\setup.ps1
.\start.ps1
```

浏览器访问 `http://127.0.0.1:8770`。默认启动真实的 openJiuwen Core 工作流；`.venv` 与 `.workswarm-venv` 分别承载应用和 WorkSwarm 运行时，两者需要不同版本的 Core。若选定的端口被占用，可运行 `.\start.ps1 -Port 8771` 并打开相应地址。安装环境后也可运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 启动原生工作台。

## 离线核查与智能体体验

1. 在浏览器首页点击「⚡ 一键实稿快启」中的 **QASPER 实稿冲突** 或 **CASIMIR 限定词**（也可手动导入 `prototype/data/real_sources/holdout/2403-00241/original.zip`），立即完成零密钥本机预审；可使用交互式五角色筛选条、「仅看涉证段落」与「导出证据批注稿（.md）」，并点击任一工单直达源码行或表格单元格。
2. 核查后打开左侧 **openJiuwen 生态**（或点击左下角 `● openJiuwen 双轨就绪` 徽章），直接体验零费用 **VerbatimEvidenceRail 实时攻防演练沙盒**（一键发起引文篡改幻觉、越权结案或非白名单工具调用攻击，现场查看真实 `AgentRail` 拦截报告与生命周期轨迹），并查看 7 项核心 SDK 状态、4 类 Hub 资产接入代码与 2 项上游 PR 链接。
3. 打开 **作者复核任务** 中的双轨协同蜂群，选择离线样例。SVG 拓扑图实时点亮执行阶段，界面标明角色夹具来源；填写作者回应后从 WAL 恢复任务，查看 0 重复模型调用的新版本与保留的分歧。
4. 要观察可重复验证的修订关闭闭环，可在 QASPER 实稿核查后点击「载入 QASPER 修复稿」（或手动导入 `dev/2105-03011/repaired.zip`），填写修订说明并复审，查看目标探针工单自动关闭并预览作者报告。
5. 在 **显示设置** 的经验工作室新增、查看或移除本机经验，生成并审签提示词演进提案（支持批准与一键回滚）。实时联网调查需先配置模型协议、地址、模型与凭据，并对本次任务明确勾选授权。

本地数据保存在所选数据目录中。源码默认使用 `demo/.local/`；个人密钥、原稿和本机数据库应保留在用户自己的环境。可从 `/api/health` 检查基础服务状态。

## Docker Compose 配置

源码包包含 Compose 配置。本轮验收使用 Windows 发行包与源码双环境；本机没有 Docker CLI，不提供 Linux/macOS 一键安装承诺。在具备 Docker Engine 和 Compose 的环境，可从 `demo/` 运行：

```sh
docker compose up --build
```

服务映射到宿主机 `127.0.0.1:8770`，本机数据卷挂载到 `/app/.local`。普通停止使用 `docker compose down`；保留数据卷即可在下次启动后继续。镜像首次构建需要能够拉取基础镜像和安装依赖。

## CLI 与离线报告

在 Web 中导出审计 JSON，例如 `audit.json`，再从 `demo/` 执行：

```powershell
.\.venv\Scripts\python.exe -m prototype.cli report audit.json --html author-report.html
```

报告包含当前审查范围、未决工单和作者回应。遇到仅有 DOI 的记录，元数据核验与全文支持关系仍需分别判断。
