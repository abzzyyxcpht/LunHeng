# 16｜第三方依赖、开源许可证与 FAQ Q40 原创代码合规清单

本文件严格响应大赛官方 FAQ Q40（“除 openJiuwen 官方组件外，第三方开源项目有效代码占比不超过 30%，通用依赖须注明来源、版本、协议及用途”），完整来源与底层明细亦见 `demo/THIRD_PARTY.md` 与 `release/V8-Round4/windows_release/v8-round4-release-manifest.json`。

---

## 1. 原创业务代码与第三方代码边界核算（RC1 实测快照）

> 严格口径：不将任何第三方 pip 包源码或测试代码计入团队原创，仅统计当前 `release/v8.0.0-rc1` 代码树中团队自主编写的业务与工程源码。

| 类别 | 文件数 | 代码行数（LOC） | 归属与协议 | 备注 |
|---|---:|---:|---|---|
| 核心后端原型 (`demo/prototype/**/*.py`，不含 `tests/`) | `122` | `116,282` | 团队 100% 原创（Apache-2.0） | 确定性引擎、规则包、多模态 V2、跨论文 V2、专家协作 V2、长任务中心、模型韧性网关、API/CLI/MCP |
| 原生前端工作台 (`demo/prototype/web/*.{html,js,css}`) | `61` | `48,499` | 团队 100% 原创（Apache-2.0） | **零第三方前端重框架**（无 vendored React/Vue/Three.js 等库，`0` 个第三方 JS 包） |
| 构建、验收与原生启动器 (`demo/tools/**/*.{py,c,nsi}`) | `118` | `33,122` | 团队 100% 原创（Apache-2.0） | 含 C11 原生启动器 `launcher.c` 与 NSIS 安装脚本 |
| 仓库内逐字复制的第三方业务代码 | `0` | **`0`** | — | **逐字复制第三方业务代码占比 = `0%`（严格满足 ≤ 30%）** |

---

## 2. 核心运行依赖明细（均通过 pip 声明安装，未复制源码）

### 2.1 openJiuwen 官方生态组件（FAQ Q40 明确豁免且鼓励深度使用）

| 依赖包 | 锁定版本 | 来源 | 开源协议 | 在本作品中的具体用途 |
|---|---|---|---|---|
| `openjiuwen` (`agent-core`) | `0.1.19.post2`（应用）/ `0.1.19`（Swarm 隔离环境） | https://github.com/openJiuwen-ai/agent-core | Apache-2.0 | `Workflow` 图编排、`AgentRail` 逐字护栏基类、`LocalFunction` 工具注册、隐私日志与 `ProviderType` |
| `workswarm` (`jiuwenswarm`) | `0.2.7` | https://github.com/openJiuwen-ai/jiuwenswarm | Apache-2.0 | 隔离子进程运行 `SwarmFlow` 多智能体编排与人工 WAL 关口 |

### 2.2 通用第三方 Python 运行依赖（完整 163 包版本锁定见 `v8-round4-release-manifest.json`）

| 依赖包 | 锁定版本 | 来源 | 开源协议 | 在本作品中的具体用途 |
|---|---|---|---|---|
| `fastmcp` / `fastmcp-slim` | `3.4.9` | PyPI | Apache-2.0 | 将 6 个确定性科研核查工具暴露为标准 MCP Server |
| `mcp` | `1.30.0` | PyPI | MIT | MCP 协议客户端/服务端通信规范 |
| `pypdf` / `pdfplumber` / `pdfminer-six` | `6.21.1` / `0.11.10` / `20260107` | PyPI | BSD-3-Clause / MIT | PDF 文本与结构化版面抽取（离线无编译解析） |
| `python-docx` / `lxml` | `1.2.0` / `6.1.3` | PyPI | MIT / BSD-3-Clause | DOCX 论文解析与 XML 安全结构核验（禁 DTD/XXE） |
| `pillow` / `numpy` | `13.0.0` / `2.5.4` | PyPI | MIT-CMU / BSD-3-Clause | 光栅科研图表解码、防解压炸弹校验与像素坐标估算 |
| `httpx` | `0.28.1` | PyPI | BSD-3-Clause | 仅限白名单公开学术接口与用户授权后的模型请求传输（关闭重定向） |
| `pydantic` | `2.14.1` | PyPI | MIT | openJiuwen 与结构化契约校验 |
| `anthropic` / `openai` / `dashscope` | `1.15.0` / `3.35.1` / `1.27.8` | PyPI | MIT / Apache-2.0 | 用户自配密钥并显式授权后访问对应异构模型端点 |
| `filelock` | `4.2.4` | PyPI | MIT | WorkSwarm 子进程并发回复串行化锁 |
| `cryptography` / `pywin32-ctypes` | `50.0.2` / `0.2.3` | PyPI | Apache-2.0/BSD / BSD | Windows DPAPI 本机凭据保护支撑 |
| CPython + Tcl/Tk / NSIS / MinGW-w64 | `3.13.9` / `8.6` | PSF / NSIS | PSF / zlib | Windows x64 便携运行环境、桌面窗口与用户级安装向导 |

---

## 3. 公开科研测试语料许可署名

- **QASPER** (`2021.naacl-main.365.pdf`)、**SciFact** (`2020.emnlp-main.609.pdf`) 及 7 篇真实 arXiv 源工程均采用 **CC BY 4.0**（PaperQA2 源工程为 **CC BY-SA 4.0**，严格保留原署名与许可，不以 Apache-2.0 覆盖 BY-SA）；所有合成测试样例均显式标注 `synthetic_controlled`。
