# 《论衡 LunHeng》V8.0 Round 3 — 洁净环境部署指南与便携运行时验收报告

- **自动验证脚本**：`demo/tools/verify_v8_round3_clean_deploy.py`
- **原始实测回执**：`release/V8-Round3/validation/v8-round3-clean-deploy-receipt.json`
- **验收结果**：
  - **12 步洁净环境部署验收（中文 + 空格路径 + 程序与用户数据目录分离）**：**12/12 PASS**（耗时 `14,008.14 ms`）
  - **Windows 嵌入式便携运行时兼容验收（只读复用 `LunHeng-Portable/runtime/python.exe`）**：**5/5 PASS**（耗时 `7,191.79 ms`）

---

## 一、标准洁净环境部署步骤

### 1.1 运行环境要求
- **操作系统**：Windows 10 / 11 x64（已实测中文路径与含空格目录）；Linux / macOS 兼容 Python 标准核心。
- **Python 版本**：Python 3.11+（推荐 3.13.9）。
- **核心离线依赖**：标准库即可启动核心服务；建议安装 `requirements.txt`（`pypdf`、`pydantic`、`httpx`、`openjiuwen`）。
- **可选增强依赖**：`PIL`、`numpy`、`matplotlib`、`fastmcp`、`playwright` 缺失时系统均已验证可优雅降级运行（如多模态图表自动切换至 `portable_stdlib_lightweight` 模式）。

### 1.2 必选打包目录规范（Round 3 实测确认）
在脱离开发仓库独立部署时，应用根目录（`<APP_DIR>`）须完整包含以下 8 项，**严禁**携带 `__pycache__`、`*.pyc`、开发期 `.local/*.sqlite3` 或任何明文密钥：
1. `prototype/`
2. `config/`
3. `examples/`
4. `ecosystem/`（**重要**：`connector_probe.py` 与 `cross_paper_network_v2.py` 运行时引用 `ecosystem/academic-citation-connector/`，打包时须随主程序一同分发）
5. `requirements.txt`
6. `start.ps1`
7. `LICENSE`
8. `THIRD_PARTY.md`

### 1.3 程序目录与用户数据目录分离启动命令（PowerShell）

```powershell
# 示例：中文 + 空格路径，且程序目录与用户数据目录完全分离
$APP_DIR  = "D:\科研软件\论衡 V8 Round3\app"
$DATA_DIR = "D:\科研软件\论衡 V8 Round3\user data"
New-Item -ItemType Directory -Force -Path $DATA_DIR | Out-Null

Set-Location $APP_DIR
python -m prototype.server --host 127.0.0.1 --port 8765 --mode offline-rules --db "$DATA_DIR\sessions.sqlite3"
```

启动后访问 `http://127.0.0.1:8765/` 即可进入现代化 Web 工作台 V3；所有 SQLite WAL 数据库（`sessions.sqlite3`、`projects.sqlite3`、`v8_workspace_v2.sqlite3`、`v8_expert_runs.sqlite3`、`v8_quality_rules.sqlite3`、`v8_demo_runs.sqlite3` 等）均只写入 `$DATA_DIR`，**绝不在 `$APP_DIR\.local` 下产生写入残留**，确保程序升级或卸载不丢失用户科研数据。

---

## 二、CLI 常用命令速查（含 Round 3 新增子命令）

```powershell
# 1. 运行 12 幕真实 CC BY 4.0 论文（QASPER）演示并导出 Markdown 报告
python -m prototype.cli v8-demo-12act --mode normal_offline_deterministic --markdown demo_report.md --force

# 2. 对公开论文或本地稿件生成 Agent 可审计执行轨迹 JSON
python -m prototype.cli v8-trace-explorer qasper_2021 --json trace.json --force

# 3. 执行 V8 Round 3 Benchmark V3（全离线，支持附加 12 项主动错误分析）
python -m prototype.cli v8-benchmark-v3 --include-error-analysis --json bench_v3.json --force

# 4. 启动 FastMCP / Native stdio MCP 工具服务（6/6 工具对等）
python tools\serve_mcp.py
```

---

## 三、12 步洁净环境实测回执摘要（`12/12 PASS`）

测试目录：`%TEMP%\论衡 V8 Round3 洁净测试 60599b\app` 与 `...\user data`（中文 + 空格 + 完全分离，隔离所有开发库与外部凭据）：

| 步骤 | 验收动作 | 实测关键证据 | 耗时 (ms) | 结果 |
|---:|---|---|---:|---|
| 1 | 洁净目录解包与零脏文件核验 | 467 文件 / 58.55 MB；`__pycache__=0`、`*.pyc=0`、开发 DB=0 | 447.46 | PASS |
| 2 | 洁净进程启动与健康检查 | `/api/health` 200（`llm_called=false`）；外部凭据隔离（`configured=false`） | 4664.60 | PASS |
| 3 | Web UI 静态资源可达性 | `/`、`v8_workspace_v3.js`、`v8_workspace_v3.css` 全部 HTTP 200 | 131.40 | PASS |
| 4 | 创建隔离科研项目 | `POST /api/projects` → `prj_cd0dc9994474` | 39.27 | PASS |
| 5 | 导入真实长论文 | QASPER 12 页 PDF + LaTeX 范例稿（17 段 2 表）均 HTTP 200 | 765.20 | PASS |
| 6 | 运行深度科研质量引擎 V2 | `engineering_cs / ml_benchmark` · 10 维 · 8 规则 · 0 LLM | 1321.84 | PASS |
| 7 | 触发动态专家与五阶段反证 | 4 专家执行 + 独立性诚实标注 `独立性未充分确认` | 3063.53 | PASS |
| 8 | 创建工单 V2 并验证模型关闭 403 | 创建 `tkt_c045f4e83acf`；模型越权关闭返回 **HTTP 403** | 93.60 | PASS |
| 9 | 提交实质修订并计算影响图 | `changed_paragraph_ids=["PG1-P1"]` + 最小复核计划生成 | 9.42 | PASS |
| 10 | 执行定向增量复核 | 工单流转至 `Resolved`，沉淀决策记忆 1 条，SHA-256 链 valid | 2435.46 | PASS |
| 11 | 导出 Markdown 质量报告 | 5,082 字符报告生成并计算 SHA-256 | 3.12 | PASS |
| 12 | 停机重启持久化与数据分离核验 | 重启后项目/工单/记忆/专家轨迹 100% 留存，审计链头哈希完全一致，`app/.local` 未创建 | 924.04 | PASS |

---

## 四、Windows 嵌入式便携运行时兼容性实测（`5/5 PASS`，零改动 V7 正式产物）

为遵守 V7.0.0 绝对不可变铁律，Round 3 **不覆盖** 根目录已封版的 V7 `论衡.exe` / `论衡安装程序.exe` / `论衡-Windows-x64-免安装.zip` / `LunHeng-Portable/`，而是以**严格只读方式**调用 `LunHeng-Portable/runtime/python.exe`（CPython 3.13.9，剥离 V7 源码路径）独立运行 V8 Round 3 全量核心链路，实测 **5/5 PASS**：
1. 全部 9 个 V8 核心模块在缺失 `PIL` / `numpy` / `matplotlib` / `fastmcp` / `playwright` / `openjiuwen.core` 环境下零报错导入；
2. 便携嵌入式运行时成功启动 `prototype.server` 并返回 `/api/health` HTTP 200；
3. QASPER 12 页 PDF 解析、Quality V2、动态专家协作 V2 全部运行通过；
4. 多模态图表 V2 在无 PIL/numpy 条件下自动切换 `portable_stdlib_lightweight` 完成真实 PNG 解析（`25.83 ms`）；
5. 临时运行目录执行完毕自动清零，零修改原有 `LunHeng-Portable/` 目录。
