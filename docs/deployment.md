# 《论衡 LunHeng》V8.0.0 部署与运行说明

本说明适用于 V8.0.0 正式竞赛版。核心确定性核查与默认 `openjiuwen-workflow` 三阶段图**无需任何外部 API Key**即可运行；在线模型调用完全可选且需显式授权。

## 一、环境依赖与版本要求

| 运行方式 | 系统与依赖 | 是否需联网安装 | 是否需模型 Key |
|---|---|---|---|
| Windows 免安装便携 ZIP（推荐） | Windows 10/11 x64（内置 CPython 3.13.9 + `openjiuwen` SDK） | 不需要（仅下载 ZIP 需要） | 不需要 |
| Windows 用户级 NSIS 安装版 | Windows 10/11 x64（安装到 `%LOCALAPPDATA%\Programs\LunHeng-V8`，无需管理员） | 不需要 | 不需要 |
| 源码 Web / CLI / MCP | Python 3.11–3.13；`demo/requirements.txt` + 独立 `requirements-workswarm.txt` | 首次安装依赖需联网 | 核心离线流程不需要 |
| Docker Compose | Docker Desktop（Linux containers） | 首次构建镜像需拉取基础镜像与 pip 依赖 | 不需要 |

未做商业 EV 代码签名，Windows SmartScreen 首次提示“未知发布者”属预期现象，可先核对下方 SHA-256 再选择“仍要运行”。

## 二、方式一：Windows 免安装便携 ZIP（评委最简路径）

1. 打开发布页：**https://github.com/abzzyyxcpht/LunHeng/releases/tag/v8.0.0**
2. 下载文件：**`LunHeng-v8.0.0-Windows-x64-Portable.zip`**
   - 大小：`228215812` 字节（`217.64 MB`）
   - SHA-256：`c61e25cafbb204e2006a748fe2918a30d332a30e46cd816ed9d5e60d4f41ecbb`
3. 完整解压到本地目录（已验证支持中文与含空格路径，例如 `D:\Demo\论衡 V8\`）。
4. 双击目录中的 **`论衡.exe`**（或 `LunHeng.exe`）。程序默认直接打开 **V8 科研工作台**，不再进入旧版首页。
5. 如未自动打开窗口或需要纯网页版，也可在解压目录运行：
   ```powershell
   .\runtime\python.exe -B -m prototype.server --host 127.0.0.1 --port 8770 --engine openjiuwen-workflow
   # 浏览器访问 http://127.0.0.1:8770
   ```
   上述命令已实测随包 `python313._pth` 配置直接可用；推荐评委优先双击 `论衡.exe` 进入图形工作台。

SHA-256 校验命令（PowerShell）：
```powershell
Get-FileHash -Algorithm SHA256 .\LunHeng-v8.0.0-Windows-x64-Portable.zip
# 与上方 SHA-256 一致
```

## 三、方式二：Windows 用户级 NSIS 安装包

- 下载文件：**`LunHeng-v8.0.0-Windows-x64-Setup.exe`**
  - 大小：`203527010` 字节（`194.10 MB`）
  - SHA-256：`544268f41ac987eefd0553064527d4430007dd85fe3da9c60cd638823fd75617`
- 图形安装：双击后按提示安装；默认路径 `%LOCALAPPDATA%\Programs\LunHeng-V8`，开始菜单快捷方式名为“论衡工作台 V8”，与历史版本完全隔离。
- 静默安装示例（无需管理员）：
  ```powershell
  .\LunHeng-v8.0.0-Windows-x64-Setup.exe /S
  ```
- 卸载与数据保留：卸载只删除程序文件与注册表项，用户项目、工单与审计数据库完整保留在用户数据目录，重装后可继续读取。

## 四、方式三：源码部署（Windows / Linux / macOS）

### 4.1 Windows 一键脚本（推荐，自动建立双环境避免依赖冲突）

PowerShell 执行：
```powershell
git clone https://github.com/abzzyyxcpht/LunHeng.git
cd LunHeng\demo
.\setup.ps1
.\start.ps1
```
`setup.ps1` 创建两个隔离环境：`.venv`（`openjiuwen==0.1.19.post2`）与 `.workswarm-venv`（`workswarm==0.2.7` + `openjiuwen==0.1.19`）。`start.ps1` 默认以 `--engine openjiuwen-workflow` 启动并访问 `http://127.0.0.1:8770`。

### 4.2 手动双环境安装（跨平台等效）

Windows PowerShell：
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
py -3.13 -m venv .workswarm-venv
.\.workswarm-venv\Scripts\python.exe -m pip install -r requirements-workswarm.txt
.\.venv\Scripts\python.exe -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```
macOS / Linux：
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
python3 -m venv .workswarm-venv
.workswarm-venv/bin/python -m pip install -r requirements-workswarm.txt
.venv/bin/python -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```

参数说明：服务真实参数名为 **`--engine`**，可选值 `openjiuwen-workflow`（默认，使用 openJiuwen Workflow 图）与 `offline-rules`（纯规则直跑，仅作极简排障备用）。`quickstart.py` 在检测到 `openjiuwen` 时自动选 `openjiuwen-workflow`，纯标准库 `-S` 运行自动降级 `offline-rules`。

### 4.3 CLI 验证命令（在 `demo/` 目录执行）

```bash
python -B -m prototype.cli --help
python -B -m prototype.cli readiness
python -B -m prototype.cli v8-tasks --action list
python -B -m prototype.cli v8-model-eval --mode readiness
python -B -m prototype.cli v8-benchmark-v4
```
核心离线 `check` 在存在已确认工单时返回退出码 `1`（用于 pre-commit / CI 门禁），修复复核通过返回 `0`，这是正常业务语义而非程序崩溃。

### 4.4 MCP 工具服务自检与接入

```bash
python tools/serve_mcp.py --check --json
python tools/serve_mcp.py
```
暴露 6 个确定性工具：`lunheng_check_data_integrity`、`lunheng_check_statistics`、`lunheng_check_claim_scope`、`lunheng_check_references`、`lunheng_check_numeric_consistency`、`lunheng_compute_facts`。默认使用 FastMCP 3；若环境仅有 `fastmcp-slim`（如便携运行时），自动回退到已随包安装的官方 `mcp 1.30.0` 服务端，6 工具 schema 与返回完全一致。服务以 stdio 运行，不占用端口、剥离凭据变量并阻断外网连接。

## 五、方式四：Docker Compose 部署

在 `demo/` 目录执行：
```bash
docker compose up --build -d
docker compose ps
# 浏览器访问 http://127.0.0.1:8770
```
- `docker-compose.yml` 将宿主机端口绑定在 `127.0.0.1:8770`，数据持久化在命名卷 `lunheng_local`。
- 容器以 `--engine openjiuwen-workflow` 启动，健康检查每 15s 探测 `/api/health`；镜像内包含独立 `/opt/workswarm-venv` 与 `evidence/benchmark` 基准文件。
- 端口映射请保持默认 `127.0.0.1:8770:8770` 并用浏览器访问 `http://127.0.0.1:8770`：服务端内置精确 Host 防伪（DNS-rebinding）白名单（`127.0.0.1:8770` / `localhost:8770`），自定义宿主机端口映射到 8770 时浏览器 Host 头端口不一致会被 403 拦截，这是预期的安全设计。
- 停止并保留数据：`docker compose down`；彻底重置演示数据：`docker compose down -v`。

## 六、在线模型配置（可选，核心演示不依赖）

- 本机图形配置（MiniMax Anthropic 协议，DPAPI 加密存储于程序目录之外）：运行 `demo/tools/configure_model.ps1`，或在 Web 顶栏“模型设置”中配置并测试。
- 在线评测/多协议网关环境变量：`DEEPSEEK_API_KEY`、`DASHSCOPE_API_KEY`、`MODELARTS_API_KEY`、`ANTHROPIC_API_KEY`、`OPENAI_API_KEY`（任选至少 2 个有余额供应商用于在线对比评测）。**切勿将 Key 写入仓库、`config/` 或提交包**。
- 隐私门禁：默认 `allow_external_transmission=False`；未显式勾选外发同意时，系统不会把稿件发送至外部模型服务。

## 七、3 分钟评委推荐体验动线（零 Key 全流程）

1. **0:00–0:30 开箱直达**：启动后已在 V8 科研工作台；选择“真实公开长论文：QASPER”，点击 **“一键全链路质检与反证”**（首次会完成 SDK 后台预热，热态约数百毫秒）。
2. **0:30–1:15 证据与防幻觉**：在“阅读器 V3”点击任意风险工单“定位原文”，查看段落高亮与证据卡；打开“工单 V2 中心”，点击“验证硬门禁：模拟模型越权关闭”（返回 HTTP 403，属安全门禁生效，不是系统错误）。
3. **1:15–2:05 修订与复核闭环**：在工单中先试口头解释（未改正文，保持未关闭），再载入修订文本或改回真实数值执行定向复核，观察状态与 Diff 更新、审计链 `valid=true`。
4. **2:05–2:40 长期任务与框架编排**：切到“长期任务中心”点击“创建并运行至人工确认”或“模拟中断（WAL 断点）”，执行续跑并观察 `重复执行=0`；再切到“Agent 轨迹”顶部查看 **openJiuwen Workflow 真实编排回执**（Workflow ID、Session ID、3 个节点摘要）。
5. **2:40–3:00 生态证明**：切到侧栏“openJiuwen 生态”或打开 `ecosystem_report.md` 中的 Hub 链接，查看 7 套已正式上架资产与已合入上游 PR `#4129`。

## 八、常见问题与异常处理 FAQ

- **Q：为何桌面显示“Workflow 离线编排 · 模型未调用”？** 这是刻意设计的诚实提示：当前主链路在跑真实 openJiuwen 图与确定性节点，未向外部大模型付费发送稿件。
- **Q：为什么模型相关按钮返回 409 或专家面板提示未配置？** 洁净机器未配 Key 时的预期保护性响应，不影响 Track A 全部离线核查、报告导出与长期任务。
- **Q：历史 MiniMax 账户提示 HTTP 402？** 表示外部供应商账户余额不足，系统归入外部计费阻塞并降级离线，不是代码缺陷；更换有余额 Key 即可在线调用。
- **Q：端口被占用？** `quickstart.py` 自动选择空闲端口；`server.py` 可换 `--port 8766`。启动失败先看终端中文提示（缺依赖时会列出 `setup.ps1` 修复指引）。
- **Q：公网在线体验地址？** 本作品为单机本地优先的科研工作台，服务默认绑定 `127.0.0.1` 且不含多租户鉴权，为数据安全不提供裸奔公网实例；评委通过便携 ZIP、一键脚本或 Docker 可在 1–3 分钟内本地独立体验完整闭环。
