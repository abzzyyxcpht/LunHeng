# 《论衡 LunHeng》V8.0 Round 4 — 独立部署、安装、校验与故障排查指南

本指南适用于科研作者、评审专家与开源社区开发者，说明如何在**不依赖开发环境**的干净机器上校验、安装、运行、升级、卸载《论衡 LunHeng》V8.0 Round 4，并说明数据隔离与离线安全边界。

---

## 1. 交付物获取与 SHA-256 校验（强烈推荐先核验）

所有 V8 Round 4 Windows 正式发行物位于 `release/V8-Round4/windows_release/`，完整哈希清单见 `release/V8-Round4/SHA256SUMS.txt`：

| 交付形态 | 文件名 | 大小 | SHA-256 | 适用场景 |
|---|---|---:|---|---|
| **Windows 免安装版** | `论衡-V8-Round4-Windows-x64-免安装.zip` | `199.85 MB` (`209,553,466 B`) | `cf02144d2bfda806c11bf8b1fb5591f901eeba71397183775586d7d86c0d37e3` | U 盘/竞赛评审机零安装解压即用、与 V7 并行共存 |
| **Windows 安装程序** | `论衡-V8-Round4-安装程序.exe` | `180.02 MB` (`188,767,987 B`) | `4ec7aabc767f98bb27fcae3907d8fe060035c6062681788d73a9e855f2c95972` | 个人 Windows 10/11 工作站用户级免管理员安装与开始菜单集成 |
| **源码 / CLI / MCP / Docker** | 仓库 `demo/` 目录（分支 `feature/v8-round4-release-readiness`） | 源码树 `357` 核心文件 | `source_tree_sha256: 0b37500f85cfdc2a99253c000d4afbe99a8831011096f04aad59426bb818c770` | macOS / Linux / CI 流水线 / 二次开发 |

Windows PowerShell 校验示例：

```powershell
Get-FileHash ".\论衡-V8-Round4-Windows-x64-免安装.zip" -Algorithm SHA256
Get-FileHash ".\论衡-V8-Round4-安装程序.exe" -Algorithm SHA256
```

---

## 2. 方式一：Windows 10/11 免安装便携版（推荐评审与快速体验）

1. 将 `论衡-V8-Round4-Windows-x64-免安装.zip` 解压至任意可写路径（已实机验证支持**中文与空格路径**，例如 `D:\科研工具\论衡 V8\`）。
2. 双击目录内 `论衡.exe`（或 `LunHeng.exe`）启动原生桌面窗口，程序将自动拉起本地环回服务（`127.0.0.1` 自动选空端口）并打开现代化工作台。
3. **仅启动本地 Web/API 服务（可选高级用法）**：
   ```powershell
   $env:LUNHENG_DATA_DIR = "D:\LunHengData"
   .\runtime\python.exe -m prototype.server --host 127.0.0.1 --port 8765 --mode offline-rules
   ```
   随后浏览器访问 `http://127.0.0.1:8765/`。

---

## 3. 方式二：Windows 10/11 NSIS 用户级安装程序

- **无需管理员权限**：默认安装至 `%LOCALAPPDATA%\Programs\LunHeng-V8`，注册表写入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\LunHeng.Desktop.V8`，**与 V7.0.0 完全隔离、互不覆盖**。
- **交互安装**：双击 `论衡-V8-Round4-安装程序.exe`，按向导选择安装路径（支持中文与空格）。
- **企业/脚本静默安装**：
  ```powershell
  # 注意：NSIS 规定 /D= 必须是最后一个参数且不带外层双引号
  .\论衡-V8-Round4-安装程序.exe /S /D=D:\Apps\论衡 V8
  ```
- **安全卸载与数据保留**：
  - 通过“Windows 设置 → 应用”或运行安装目录内 `卸载论衡-V8.exe`（静默参数 `/S`）卸载。
  - **卸载仅清除程序目录、注册表键与开始菜单项（已实机验证零程序残留）**；用户科研项目、工单、SQLite WAL 长任务状态、审计链与 DPAPI 加密凭据全部安全保留在独立用户数据目录中，重新安装后可无缝继续读取。

---

## 4. 数据与程序严格分离目录结构

| 目录用途 | 默认位置（可通过 `LUNHENG_DATA_DIR` 覆盖） | 说明 |
|---|---|---|
| **程序目录** | `%LOCALAPPDATA%\Programs\LunHeng-V8\` 或便携解压目录 | **只读运行**，已实机验证运行期间写入 `0` 个 SQLite 文件 |
| **用户科研数据目录** | `%LOCALAPPDATA%\LunHeng\`（或 `LUNHENG_DATA_DIR` 指定目录） | 存放 9 个隔离 SQLite WAL 数据库：`projects.sqlite3`、`sessions.sqlite3`、`agent_tasks.sqlite3`、`experience.sqlite3`、`v6_benchmarks.sqlite3`、`v8_quality_rules.sqlite3`、`v8_expert_runs.sqlite3`、`v8_workspace_v2.sqlite3`、`v8_long_tasks.sqlite3` |
| **模型 API 密钥** | Windows DPAPI 本机用户加密存储或进程环境变量 | 严禁明文写入配置/日志/审计链；未配置密钥时系统以 100% 离线确定性轨道运行 |

---

## 5. 方式三：源码、CLI 与 MCP 服务部署（Windows / Linux / macOS）

### 5.1 环境要求
- Python `3.11+`（推荐 `3.13`）
- 核心离线确定性轨道仅需极少第三方依赖；完整智能体/MCP/PDF 能力建议安装 `openjiuwen>=0.1.19`、`fastmcp`、`pypdf`、`pillow`、`numpy`。

### 5.2 启动 Web 服务与 CLI 常用命令

```bash
cd demo
python -m prototype.server --host 127.0.0.1 --port 8765 --mode offline-rules
```

常用 CLI 子命令（`python -m prototype.cli ...`）：
- `readiness`：12 维投稿就绪核查
- `v8-tasks --data-dir <dir> list|followups|show`：查看与治理长期科研任务中心状态及主动跟进项
- `v8-model-eval --mode contracts|readiness|degradation`：运行 9 项异构模型契约检查、零费用凭据就绪评估与 10 项容灾降级演练
- `v8-benchmark-v4`：独立复现 48 例 Benchmark V4 离线评测

### 5.3 MCP Server 接入
- 支持标准 FastMCP 与 openJiuwen Native MCP 双协议，核心核查结果与 CLI 逐字一致，日志流遵循 `stderr` 净化以保护 `stdout` JSON-RPC 通道。

---

## 6. 在线异构模型可选配置（零强制依赖）

- 系统默认 **100% 离线零外部调用**（`llm_called=false`、`external_network_calls=0`）。
- 如需开启在线异构模型对照评测，须先配置至少 **2 个独立有效余额** 供应商环境变量（如 `DEEPSEEK_API_KEY`、`DASHSCOPE_API_KEY`、`MODELARTS_API_KEY`、`ANTHROPIC_API_KEY`、`LUNHENG_API_KEY`），且在调用时由用户显式勾选外发隐私授权（`allow_external_transmission=True` + `redact_sensitive=True`）。
- 任何模型建议均受 `VerbatimEvidenceRail` 逐字引文校验、仅作候选建议展示，**绝不能绕过人类作者自动关闭工单、批准长任务或晋升规则**。

---

## 7. 安全部署边界与常见问题排查

1. **仅限本地环回监听**：默认绑定 `127.0.0.1`，内置 Host/Origin 校验、SSRF 白名单与防重定向上游拦截。切勿在未配置反向代理身份认证与 HTTPS 的情况下直接暴露至公网。
2. **Windows Defender / SmartScreen 首次冷启动较慢**：首次解压至新目录启动时，Windows Defender 实时扫描打包的 `studio-sdk` 文件可能使首次完整 SDK 加载耗时数秒至数十秒，后续二次启动恢复毫秒级响应。
3. **端口被占用**：原生 `论衡.exe` 会自动探测可用本地端口；命令行启动时如遇端口冲突请更换 `--port`。
4. **Windows SmartScreen 提示**：未签名开源发行包首次执行可能弹出未知发布者告警，请先核验第 1 节 SHA-256，确认一致后点击“更多信息 → 仍要运行”。
