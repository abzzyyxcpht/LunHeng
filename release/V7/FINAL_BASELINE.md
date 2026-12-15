# 《论衡 LunHeng》Flagship V7 最终发布基线记录（FINAL_BASELINE）

- **记录时间 (UTC)**：`2026-12-15T11:13:00Z`
- **产品定位**：AI-native Scientific Research Integrity & Submission Readiness Workspace

## 1. 主机与构建工具链版本

| 组件 | 实测版本 / 路径 |
|---|---|
| 操作系统 | `Microsoft Windows 11 家庭版 中文版 10.0.26200 Build 26200` |
| 开发环境 Python | `Python 3.13.9`（`demo\.venv\Scripts\python.exe`） |
| 便携运行时 Python | `Python 3.13.9`（`LunHeng-Portable\runtime\python.exe`，嵌入式隔离运行） |
| Node.js | `v24.14.0` |
| C 编译器 / 资源工具 | `gcc.exe (GCC) 16.2.0` (`x86_64-w64-mingw32`) + `windres.exe` |
| Windows 安装包工具 | `makensis.exe` (`v11-Oct-2026.cvs`) |
| 核心框架依赖 | `openjiuwen 0.1.19.post2` · `workswarm 0.2.7` · `fastmcp 3.4.9` · `Pillow 13.0.0` · `numpy 2.5.4` · `pypdf 6.21.1` · `pdfplumber 0.11.10` · `matplotlib 3.11.2` · `python-docx 1.2.0` |
| 构建脚本 | `demo/tools/build_desktop_release.py` + `demo/tools/dev_snapshot.py` + `demo/tools/stage_desktop_sdk.py` |

## 2. 源码版本与发行批次演进对照

| 发行阶段 | 目录 / 产物 | 对应 Git 基线 | 说明 |
|---|---|---|---|
| **历史 V6 旧版（待替换）** | 根目录 `论衡-Windows-x64-免安装.zip`（206,781,337 B）、`论衡安装程序.exe`（111,941,996 B） | 2026-12-12 历史成品 | V6 自审披露的旧版，本轮将由 V7 最终封版构建完全替换 |
| **公开仓 V6 封版提交** | `https://github.com/abzzyyxcpht/LunHeng` (`main`) | `b6a225706051155e1cee81106f6a2a2d3c2182a5` | Flagship V6 公开提交 |
| **V7 首轮候选构建（RC0 · 已备份保留）** | `demo/.local/desktop-release/`：`论衡-Windows-x64-免安装.zip`（208,518,690 B，SHA-256 `c74000748b85acf89e49357e3d74b221a10e780e3ab3f64b80753daeb034134b`）、`论衡安装程序.exe`（113,395,057 B，SHA-256 `0dc324d7fc35f64cd5a53a7e37cbb507409a2f24691202fa68fd0797c0665709`） | V7 首轮打包（早于 `HTTP 402 -> blocked_insufficient_balance` 修复） | 仅作 RC0 历史留底，不作为最终发行物 |
| **V7 最终正式封版构建（Final Release `v7.0.0`）** | `demo/.local/desktop-release-v7-final/` → 同步至 `release/V7/binaries/`、`LunHeng-Portable/` 与根目录：`论衡.exe`（`76,288 B`，SHA-256 `37827c5e17158777...`）、`论衡-Windows-x64-免安装.zip`（`208,629,088 B`，SHA-256 `a7b0c2c92222df74...`）、`论衡安装程序.exe`（`187,876,084 B`，SHA-256 `70fbbc20dc5e6e1e...`） | 17 套回归 **143/143 PASS** + 洁净环境修复（`ecosystem/` 随包 + `ecosystem_telemetry.py` 首启延迟导入 <1s）后的最终源码树（`source_tree_sha256: 82e545cb194a7097...`，319 文件） | 含统一 `release-manifest.json`，4/4 中文含空格洁净目录验收 PASS，卸载保留用户数据 |

## 3. V7 新增核心模块清单

- `demo/prototype/multimodal_figure_engine.py`（`lunheng.multimodal-figures.v7`）
- `demo/prototype/cross_paper_evidence.py`（`lunheng.cross-paper-evidence.v7`）
- `demo/prototype/v7_planner_tools.py` + `demo/prototype/tool_registry.py`（16 项声明式工具）
- `demo/prototype/v7_model_eval.py`（`lunheng.multi-model-eval.v7`，含 6 态诚实状态分类与隐私门禁）
- `demo/prototype/deep_quality_engine.py`（`lunheng.deep-quality.v7`）
- `demo/prototype/project_knowledge_space.py`（`lunheng.project-knowledge-space.v7`）
- `demo/prototype/v7_security_compliance.py`（`lunheng.security-compliance.v7`，12 项多模态与跨文献安全不变量）
- `demo/prototype/v7_api_bridge.py`（12 项 V7 REST API + CLI 桥接）
- `demo/prototype/web/v7_flagship.css`、`v7_multimodal_reader.js`、`v7_knowledge_and_quality.js`、`v7_benchmark_dashboard.js`
