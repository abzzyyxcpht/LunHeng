# 《论衡 LunHeng》V8.0 Round 4.1 — Windows 发行物最终实机验收报告

- **验证时间（UTC）**：`2026-12-18T08:58:44.920282Z`
- **验证宿主环境**：`Windows-11-10.0.26200-SP0` (`AMD64`)，非管理员用户级安装（`HKCU`），测试全程清空宿主开发虚拟环境路径（`dev_venv_scrubbed: true`），外部网络调用 `0` 次
- **自动化验证脚本**：[`demo/tools/verify_v8_round4_windows_release.py`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/demo/tools/verify_v8_round4_windows_release.py)
- **原始机读回执**：[`release/V8-Round4/validation/v8-round4-windows-release-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/validation/v8-round4-windows-release-receipt.json)
- **发行构建清单**：[`release/V8-Round4/windows_release/v8-round4-release-manifest.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/windows_release/v8-round4-release-manifest.json)
- **总体结论**：**PASS（Suite A + Suite B + Suite B.2 + Suite C 全部通过，总耗时 `377.53 s`）**

---

## 1. 最终发行物清单与确定性指纹

所有发行物均从隔离分支 `feature/v8-round4-release-readiness`（基线提交 `37ec5ae17449f63dd8b80a968c1ae57443c8baf3` + Round 4 / Round 4.1 源码树指纹 `0b37500f85cfdc2a99253c000d4afbe99a8831011096f04aad59426bb818c770`，`357` 源文件，`22,596` RECORD 校验依赖文件）一次性统一构建，**未修改任何 V7.0.0 发行物、根目录 EXE/ZIP/安装程序或 `LunHeng-Portable/`**。

| 发行物 | 版本标识 | 文件大小（字节 / MB） | SHA-256 | 条目 / 架构说明 |
|---|---|---:|---|---|
| `论衡-V8-Round4-Windows-x64-免安装.zip` | `8.0.0-round4` | `209,553,466` B（`199.85 MB`） | `cf02144d2bfda806c11bf8b1fb5591f901eeba71397183775586d7d86c0d37e3` | `26,884` ZIP 条目，CRC 全检通过，CPython `3.13.9` + `openjiuwen 0.1.19.post2` |
| `论衡-V8-Round4-安装程序.exe` | `8.0.0-round4` | `188,767,987` B（`180.02 MB`） | `4ec7aabc767f98bb27fcae3907d8fe060035c6062681788d73a9e855f2c95972` | NSIS LZMA Solid 用户级安装程序，独立注册表键 `LunHeng.Desktop.V8` |
| `论衡.exe`（内置原生启动器） | `8.0.0-round4` | `76,288` B（`74.5 KB`） | `37827c5e17158777752a3ce44ea195113a44eee20f0278362b06c38bcba498da` | MinGW-w64 `x86_64-w64-mingw32` C11 无时间戳可复现编译 |

---

## 2. 实机测试暴露并根治的两个真实生产缺陷

本轮实机洁净验收并非走过场，而是在隔离 Windows 11 环境中先后捕获并彻底修复了两项真实缺陷，随后重新统一构建并完成复测：

1. **独立运行时 `studio-sdk` 路径挂载缺失（`ModuleNotFoundError: openjiuwen.core`）**：
   - **根因**：此前仅桌面外壳 `desktop_web.py` 动态挂载了 `<exe_dir>/studio-sdk`，当独立打包的 `runtime/python.exe -m prototype.server` 直接启动时未能找到 `openjiuwen.core`。
   - **修复**：在 `demo/prototype/privacy_logging.py` 中增加 `<exe_dir>/studio-sdk` 自动挂载与 `ImportError` 优雅回退，并在 `demo/tools/build_v8_round4_windows_release.py` 构建 V8 独立运行时时将 `studio-sdk` 写入 V8 的 `runtime/python313._pth`（不触碰 V7 `LunHeng-Portable/`）。
2. **NSIS 卸载残留 `source/.local/projects.sqlite3`**：
   - **根因**：`long_task_center_v4.py` 与 `v8_api_bridge.py` 中 4 处调用 `evaluate_submission_readiness_v2(...)` 未显式传入用户数据目录的 `venue_db_path`，导致 `venue_templates.py` 默认回退写入安装目录内的 `source/.local/projects.sqlite3`，破坏程序/数据严格分离并在静默卸载后产生残留。
   - **修复**：统一透传 `venue_db_path=self.path.parent / 'projects.sqlite3'`（`long_task_center_v4.py`）与 `venue_db_path=dbs['projects']`（`v8_api_bridge.py`），重测后程序目录 SQLite 写入数降为 `0`，卸载残留文件列表为 `[]`。

---

## 3. Suite A：免安装便携版真机全链路验收（PASS）

- **测试目录（含中文与空格）**：`C:\Users\lenovo\AppData\Local\Temp\论衡 V8 Round4 洁净验收 watb894i\便携版 中文空格路径 01`
- **隔离用户数据目录**：`C:\Users\lenovo\AppData\Local\Temp\论衡 V8 Round4 洁净验收 watb894i\用户数据 便携隔离 01`
- **总耗时**：`120.43 s`

| 验收项 | 实测结果 | 证据摘要 |
|---|---|---|
| ZIP CRC 完整性与清单校验 | **PASS** | `zip_crc_ok: true`，`manifest_version: 8.0.0-round4`，`manifest_launcher_sha_matches: true` |
| 脱离开发 `.venv` 的独立运行时导入 | **PASS** | `isolated_runtime_stdout: "OK 3.13.9 8.6 0.1.19.post2"` |
| 原生 `论衡.exe` 桌面进程拉起烟测 | **PASS** | 存活 3 秒无崩溃（`3,131.73 ms`），退出码清理干净 |
| 端口占用容错 | **PASS** | `port_conflict_handled_cleanly: true` |
| 真实科研闭环（建项目→导 12 段 PDF→质量报告→建工单→修订复核） | **PASS** | `prj_e550ea1cea8c`，`tkt_f6b19b5a64f9`，`pdf_imported_paragraphs: 12` |
| 长期任务中断→WAL 零重复恢复→403 权限门禁→作者确认完成 | **PASS** | `ltask_8d675404dc5240`，`wal_zero_duplicate_executions: true`，`model_approve_blocked_403: true` |
| 模型诚实离线状态 | **PASS** | `model_resilience_honest_status: true`（`Pending External API Credentials`） |
| 进程关闭后重启数据持久化与审计链复验 | **PASS** | 项目/工单/长任务全量找回，`audit_chain_valid_boot1: true`、`audit_chain_valid_boot2: true` |
| 程序目录与用户数据目录严格分离 | **PASS** | **`program_dir_zero_sqlite_writes: true`**；全部 9 个 SQLite DB 仅落于独立用户数据目录 |

---

## 4. Suite B & B.2：NSIS 静默安装、重启、卸载与重装续接验收（PASS）

- **首次安装目录（含中文与空格）**：`...\安装版 中文空格路径 02`
- **二次重装目录（含中文与空格）**：`...\重装版 中文空格路径 03`
- **隔离用户数据目录**：`...\用户数据 安装隔离 02`

| 验收项 | 实测结果 | 证据摘要 |
|---|---|---|
| NSIS `/S /D=...` 非管理员静默安装 | **PASS** | `silent_install_exit_code: 0`，注册表 `HKCU\...\LunHeng.Desktop.V8` 写入 `DisplayVersion=8.0.0-round4`、`Publisher=不爱吃冻梨队` |
| 开始菜单与快捷方式 | **PASS** | 开始菜单目录创建成功（`start_menu_dir_created: true`）；注：静默模式 `/S` 不强制创建桌面快捷方式（`desktop_shortcut_created: false`，与安装脚本可选桌面勾选语义一致） |
| 安装版原生 `论衡.exe` 与全流程 + 重启验证 | **PASS** | `elapsed_ms: 43,613.32`，项目 `prj_ea22e4d707b7`、任务 `ltask_722a300fe82e4a`、工单 `tkt_3547360c8db0`，`program_dir_zero_sqlite_writes: true` |
| NSIS 静默卸载与零程序残留 | **PASS** | `silent_uninstall_exit_code: 0`，注册表键与开始菜单完全清除，**`remaining_program_files: []`**，**`zero_program_residue: true`** |
| 卸载后用户数据逐字节保护 | **PASS** | 卸载前后 9 个 SQLite DB 文件数量与逐字节 SHA-256 100% 一致（`user_data_preserved_byte_identical: true`） |
| Suite B.2 重装至新目录并读取保留数据 | **PASS** | `reinstall_exit_code: 0`，重装版直接读取原有项目/工单/长任务并校验 SHA-256 审计链通过（`preserved_data_readable_after_reinstall: true`、`preserved_audit_chain_valid_after_reinstall: true`） |
| 宿主机最终洁净恢复 | **PASS** | 复测完成后静默卸载重装版（`final_uninstall_exit_code: 0`），`host_clean_registry_removed: true` |

---

## 5. Suite C：发行包安全与卫生审计（PASS）

对 `论衡-V8-Round4-Windows-x64-免安装.zip`（`26,884` 条目）与 `论衡-V8-Round4-安装程序.exe` 执行全量静态扫描（耗时 `3.87 s`）：

- `zip_crc_ok`: `true`；`installer_pe_mz_ok`: `true`
- `sqlite_db_files_in_package`: `[]`（0 个数据库文件）
- `cache_or_debug_files_in_package`: `[]`（0 个 `__pycache__` / `.pytest_cache` / `.pyc` / 调试缓存）
- `unsafe_zip_paths`: `[]`（0 个路径穿越条目）
- `secret_hits_in_source`: `[]`（0 密钥/令牌泄露）
- `local_path_hits_in_source`: `[]`（0 开发者本机绝对路径残留）

---

## 6. 已知安装与平台边界

1. **Windows SmartScreen 提示**：本发行物面向开源竞赛与本地部署，未采购商业 EV 代码签名证书；首次在外部 Windows 电脑双击 `.exe` 时可能出现 SmartScreen 未知发布者提示，用户可通过“更多信息 → 仍要运行”并对照 `SHA256SUMS.txt` 核验后运行。
2. **仅构建 Windows x64 原生包**：macOS 与 Linux 用户请参照 [`V8_ROUND4_DEPLOYMENT_GUIDE.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/V8_ROUND4_DEPLOYMENT_GUIDE.md) 通过源码或 Docker 部署。
