# 《论衡 LunHeng》Flagship V7.0.0 Windows 三发行物一致性与洁净目录验收报告

- **验证时间 (UTC)**：`2026-12-15T12:15:33Z`（原始机器回执：`demo/evidence/release/v7_windows_clean_env_verification.json`）
- **测试宿主机**：`Microsoft Windows 11 家庭版 中文版 10.0.26200 Build 26200`（非管理员普通用户权限目录）
- **环境隔离声明（诚实披露）**：全部测试在宿主机 `%LOCALAPPDATA%\Temp\论衡 V7 洁净环境 <rand>\` 隔离中文含空格路径中执行，并在子进程中彻底剥离 `PYTHONPATH`、`VIRTUAL_ENV`、`PYTHONHOME`、`CONDA_PREFIX`、`CONDA_DEFAULT_ENV` 环境变量，证明发行物不依赖本机 `.venv` 或源码树；尚未在第二台全新无开发工具 Windows 虚拟机上执行异机实测，特如实标注。

---

## 一、三套统一 V7.0.0 发行物清单与同源一致性证明

全部三套发行物均由 `demo/tools/build_desktop_release.py` 从同一最终 V7.0.0 源码树（319 个源码与生态资源文件）一次性构建，内嵌完全一致的 `release-manifest.json`（`schema_version: lunheng.release-manifest.v7`，`version: 7.0.0`）：

| 发行物 | 文件路径 | 大小 (Bytes / MB) | SHA-256 | 统一源码树 Merkle Hash (`source_tree_sha256`) | 原生启动器哈希 (`launcher_sha256`) |
| --- | --- | ---: | --- | --- | --- |
| **原生桌面启动器** | `LunHeng-Portable/论衡.exe` & `release/V7/binaries/论衡.exe` | `76,288 B` (`0.07 MB`) | `37827c5e17158777752a3ce44ea195113a44eee20f0278362b06c38bcba498da` | `82e545cb194a70974a0b943d2fde94e59ab2b727a25898142e80e755aae8f9b9` | `37827c5e...`（`-Wl,--no-insert-timestamp` 字节级可复现） |
| **免安装便携 ZIP** | `论衡-Windows-x64-免安装.zip` & `release/V7/binaries/论衡-Windows-x64-免安装.zip` | `208,629,088 B` (`198.96 MB`) | `a7b0c2c92222df7495ba38117cf8b02ee0c218e3ff9a60b065198c36e23893fd` | `82e545cb194a70974a0b943d2fde94e59ab2b727a25898142e80e755aae8f9b9` | `37827c5e...`（一致） |
| **NSIS 用户级安装程序** | `论衡安装程序.exe` & `release/V7/binaries/论衡安装程序.exe` | `187,876,084 B` (`179.17 MB`) | `70fbbc20dc5e6e1e4d4cc3372df94c09dd311461cddfb126cb16b57a7da62db8` | `82e545cb194a70974a0b943d2fde94e59ab2b727a25898142e80e755aae8f9b9` | `37827c5e...`（一致） |

> **可重复构建说明**：原生启动器 `论衡.exe` / `LunHeng.exe` 使用 MinGW-w64 GCC `-Wl,--no-insert-timestamp` 编译，连续两次构建（RC0 与 Final Release）产出**字节级完全一致**的 SHA-256（`37827c5e17158777...`）；ZIP 与 NSIS 归档整体哈希会因文件 mtime、`built_at_utc` 及压缩流元数据随构建批次变化，因此系统通过 `release-manifest.json` 的 `source_tree_sha256`（对全部 319 个打包源码文件的路径+SHA-256 确定性排序哈希）与 `launcher_sha256` 严格校验三套发行物内容完全一致（`unified_manifest_consistency.consistent = true`）。

---

## 二、洁净目录与中文含空格路径 4 项端到端实测结果

| 验收场景 | 运行目录（中文+空格隔离） | 耗时 | 退出码 | 核心验证项 | 结论 |
| --- | --- | ---: | :---: | --- | :---: |
| **A1. Portable 首次冷启** | `LunHeng-Portable/` → 数据 `...\便携版 用户数据` | `6.68 s` | `0` | `manifest_v7_0_0`、`health_200`、16 工具、12/12 安全、QASPER 图表、SVG 矢量解析、跨论文、深度质量、建项目、**403 作者门禁**、写入确认记忆 | **PASS** |
| **A2. Portable 重启持久化读回** | 同目录 + 同用户数据目录 | `5.74 s` | `0` | 重启后通过 `GET /api/v7/project-space?project_id=prj_8d0b638fd2b1` 真实读回上轮写入的 `Clean Env Persistence Fact`（`restart_persisted_memory_readback = true`） | **PASS** |
| **B. 免安装 ZIP 洁净解压运行** | `...\论衡 V7 洁净环境 ...\免安装 ZIP 解压目录`（零开发环境变量） | `20.71 s` | `0` | ZIP 全量 CRC 通过、无 `.venv` 环境变量、全部 V7 引擎/安全/图表/403 门禁运行通过并洁净退出 0 | **PASS** |
| **C. NSIS 静默安装→运行→静默卸载→用户数据保留** | 安装至 `...\安装目录 论衡 V7`（非管理员），用户数据分离于 `...\安装版 用户数据` | `19.76 s` | `0` | `/S /D=...` 静默安装成功（`nsis_install_ok=true`）→ 启动跑通全部 V7 业务与建项目 → `卸载论衡.exe /S` 静默卸载清除 `论衡.exe`（`nsis_uninstall_ok=true`）→ 卸载后 `projects.sqlite3` 完好保留（`user_data_preserved_after_uninstall=true`） | **PASS** |

---

## 三、洁净环境验收捕获并根治的 3 项真实发布缺陷

本轮真实洁净环境验证并非走过场，实际捕获并彻底修复了三项此前仅在开发环境无法发现的生产缺陷：
1. **打包缺失 `ecosystem/` 目录**：初轮 Portable/ZIP 缺少 `source/ecosystem/` 导致 `/api/v7/security/audit` 与引文连接器抛出 `FileNotFoundError`。已在 `dev_snapshot.py` 与 `build_desktop_release.py` 纳入 `ecosystem/` 并验证三发行物 `v7_security_12_of_12 = true`。
2. **新机冷启加载实稿耗时 >30s**：`ecosystem_telemetry.py` 顶层急切导入 `openjiuwen` 导致新机首次调用 `/api/load-fixture` 触发 Windows Defender 扫描全部 SDK 文件而超时。改为按需延迟导入后，实测 `/api/load-fixture` 降至 **<1s**，整套便携版验收由超时降至 **5.7–6.7s**。
3. **NSIS 静默路径参数与卸载器名称规范**：确认 `installer.nsi` 遵循 NSIS §3.2.1（`/D=` 须置于命令行末尾且不加引号）且卸载器为 `卸载论衡.exe`，验证中文含空格目录安装、卸载及程序/用户数据严格分离全部通过。
