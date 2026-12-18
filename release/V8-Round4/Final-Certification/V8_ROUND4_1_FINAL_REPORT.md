# 《论衡 LunHeng》V8.0 Round 4.1 — 最终工程加固与发行认证总报告

- **项目名称**：论衡 LunHeng（`AI-native Scientific Research Integrity & Submission Readiness Workspace`）
- **认证版本**：`V8.0 Round 4.1 Certified`（开发分支 `feature/v8-round4-release-readiness`，独立工作树 `v8-round4-worktree`）
- **认证日期**：`2026-12-18`
- **认证总结论**：**25 项工程质量门禁全部通过（工程侧 100% 就绪；外部人工阻塞项全部诚实透明标定，无任何虚构数据或越权操作）**

---

## 1. 25 项最终质量门禁逐项认证表

| 编号 | 认证门禁 | 实测结果与可核查证据 | 状态 |
|---:|---|---|---|
| 01 | V7.0.0 正式版永久不可变保护 | Tag `v7.0.0` (`76a39cdc`)、`release/V7/SHA256SUMS.txt` **360/360 PASS**、比赛 ZIP `51b74607...` 零修改 | **PASS** |
| 02 | V8 R1 / R2 / R3 历史基线完整保护 | R1 `73fc8bdd`、R2 `a1463bb4`、R3 `37ec5ae1`（35/35 SHA-256）零改写 | **PASS** |
| 03 | 独立分支与独立 worktree 隔离开发 | `v8-round4-worktree` / `feature/v8-round4-release-readiness` | **PASS** |
| 04 | Windows 免安装便携版中文空格路径实机验收 | Suite A PASS：`199.85 MB` ZIP，脱离 `.venv` 导入 `3.13.9`/`0.1.19.post2`，原生 `论衡.exe` 存活无崩溃，全流程 + 重启 + 端口冲突全过 | **PASS** |
| 05 | Windows NSIS 安装/重启/卸载零残留验收 | Suite B PASS：`180.02 MB` 安装程序，`/S /D=` 中文空格路径静默安装、全流程运行、静默卸载后 **`remaining_program_files: []`** | **PASS** |
| 06 | 卸载后用户数据逐字节保留与重装续接 | Suite B & B.2 PASS：9 份 SQLite DB 逐字节 SHA-256 100% 保留，重装至新目录后直接读取旧项目/工单/长任务与审计链 | **PASS** |
| 07 | 程序目录零 SQLite 写入（严守程序/数据分离） | 修复 4 处 `venue_db_path` 透传后实测 **`program_dir_zero_sqlite_writes: true`** | **PASS** |
| 08 | 发行包全量静态安全与卫生扫描 | Suite C PASS：`26,884` 条目 0 DB、0 缓存、0 zip-slip、0 密钥、0 本地路径 | **PASS** |
| 09 | 长期任务中心 9 态严格 FSM 与防非法跃迁 | 9/9 状态实测入库，终态非法跳转均被 HTTP 400 阻断，12 并发 12×HTTP 200 | **PASS** |
| 10 | 长期任务真机 OS 进程强杀 WAL 零重复恢复 | 强杀 PID `50912` 后新进程 PID `77140` 恢复：`PRAGMA integrity_check=ok`，2 个已完成步骤复用，**`duplicate_executions=0`** | **PASS** |
| 11 | 状态驱动主动跟进与零虚假后台任务 | 实测聚合 14 项真实状态跟进，无变更轮询幂等，`zero_fake_background_jobs: true`，`0` 未授权外发 | **PASS** |
| 12 | 受治理经验沉淀 A/B 门禁与作者独占权限 | 模型审批/回滚均被 HTTP 403 阻断；未回归禁止晋升（HTTP 400）；跨项目 B 零泄露；作者回滚审计有效 | **PASS** |
| 13 | Benchmark V4（48 例）与 12 项 EA 历史弱点修复 | **48/48 PASS**，V3 14 例重放 FPR `0.1429→0.0`，0 项残留 EA 弱点 | **PASS** |
| 14 | Benchmark 独立反作弊与冻结 V3 完整度审计 | 6 核心引擎 0 case-ID 硬编码，动态 UUID 随机化稳定，内容变异精准翻转，4 份 V3 冻结文件 SHA-256 一致，0 处零分母违规 | **PASS** |
| 15 | 异构多模型 6 供应商契约与 10 项故障降级 | **21/21 pytest**、**9/9 契约**、**10/10 故障场景 PASS**；HTTP 402 独立归类外部计费阻塞 | **PASS** |
| 16 | 在线多模型评测诚实边界（绝不虚构） | **`Pending External API Credentials`**，`0` 次付费调用、`$0.00` 费用、11 项在线指标为 `null` | **PASS（诚实标定）** |
| 17 | openJiuwen 7 套 Hub 资产洁净沙箱验证 | 7/7 ZIP（覆盖全部 6 大类）隔离沙箱 `exit=0`，0 泄露；诚实标定 **`Pending Manual Upload`** + 群内催审模板 | **PASS** |
| 18 | 上游 PR 真实核验与通用候选补丁 `ToolBudgetAuditRail` | 核实 `#3731`（CLA 已签/UT 失败）、`#3729`（已被 `#3753` 替代）；新补丁 4/4 pytest PASS（本地待审阅、未擅自推送） | **PASS** |
| 19 | 全仓库跨版本全量回归（V5~V8 + Core/CLI/MCP/Desktop） | **112/112 套件、1,252/1,252 用例 PASS（0 FAIL / 0 SKIP / 0 ERROR）** | **PASS** |
| 20 | 浏览器 6 标签 × 5 视口端到端验收 | Playwright **19/19 PASS**，`1440/1280/1024/768/390px` 溢出 `0px`，外层 `.v8w-shell` 零闪烁 | **PASS** |
| 21 | 安全加固 13 域实弹对抗测试 | **13/13 PASS**（恶意文档/Prompt Injection/SSRF/XXE/SVG/穿越/隔离/密钥扫描 1,433 文件 0 泄露/外发门禁/触发器防篡改） | **PASS** |
| 22 | 10 项交互性能与高并发稳定性压测 | 性能 **10/10 低于人体工学 P95 阈值**；稳定性 **7/7 PASS**（35.21s `1,634` 请求 0 错误，RSS `+19.44 MB`） | **PASS** |
| 23 | 真实用户研究协议零虚构交付 | 4 文档 User Study V1 工具包齐全，诚实标定 **`Pending User Study`**（0 参与者） | **PASS（诚实标定）** |
| 24 | 临时文件安全清理与防误删审计 | 仅清理 `v8-round4-worktree` 缓存与临时构建目录，零误删历史/交付/用户数据（详见 `V8_ROUND4_1_CLEANUP_REPORT.md`） | **PASS** |
| 25 | 全量 `SHA256SUMS.txt` 自验与干净 Git 提交 | 双级 `SHA256SUMS.txt` 100% 自验通过，工作区零临时残留，提交于独立分支且不触碰远端/`main`/`v7.0.0` | **PASS** |

---

## 2. 本轮实机发现并解决的 3 项真实工程问题

1. **Windows 独立运行时 `studio-sdk` 挂载缺失**（`privacy_logging.py` + `build_v8_round4_windows_release.py`）：根治便携/安装版脱离 `desktop_web.py` 直启 `runtime/python.exe -m prototype.server` 时的 `ModuleNotFoundError`。
2. **NSIS 静默卸载后程序目录残留 `source/.local/projects.sqlite3`**（`long_task_center_v4.py` + `v8_api_bridge.py`）：4 处 `evaluate_submission_readiness_v2` 统一透传用户数据目录 `venue_db_path`，实现 100% 零程序残留。
3. **跨 Worktree / 独立运行环境 WorkSwarm 探测失败**（`jiuwen_swarm.py`）：自动探测打包版 `runtime/python.exe` 与父工作区 `demo/.workswarm-venv`，消除无环境变量时的误报并使全量 112 套回归实现 0 SKIP。
   > 注：已验收的 Windows 便携 ZIP 与 NSIS 安装程序（`source_tree_sha256: 0b37500f...`）通过 `论衡.exe → desktop_web.py` 启动时已自动设置 `LUNHENG_WORKSWARM_PYTHON=runtime/python.exe`；`jiuwen_swarm.py` 自动探测补丁同步合入本分支源码供 CLI 与后续打包继承。

---

## 3. 交付文档与回执索引

- 当前状态盘点：[`V8_ROUND4_1_CURRENT_STATE.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_CURRENT_STATE.md)
- Windows 实机验收报告：[`V8_ROUND4_1_WINDOWS_ACCEPTANCE_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_WINDOWS_ACCEPTANCE_REPORT.md)
- 长期运行数字主体认证报告：[`V8_ROUND4_1_LONG_RUNNING_AGENT_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_LONG_RUNNING_AGENT_REPORT.md)
- Benchmark V4 反作弊审计报告：[`V8_ROUND4_1_BENCHMARK_AUDIT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_BENCHMARK_AUDIT.md)
- openJiuwen Hub 7 套资产终审索引：[`V8_ROUND4_1_HUB_FINAL_INDEX.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_HUB_FINAL_INDEX.md)
- openJiuwen 生态贡献边界证明：[`V8_ROUND4_1_ECOSYSTEM_CONTRIBUTION_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_ECOSYSTEM_CONTRIBUTION_REPORT.md)
- 最终全量回归与多维测试报告：[`V8_ROUND4_1_FINAL_TEST_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_FINAL_TEST_REPORT.md)
- 独立部署与运维指南：[`V8_ROUND4_DEPLOYMENT_GUIDE.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/V8_ROUND4_DEPLOYMENT_GUIDE.md)
- 已知限制终审声明：[`V8_ROUND4_1_KNOWN_LIMITATIONS.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_KNOWN_LIMITATIONS.md)
- 安全清理审计报告：[`V8_ROUND4_1_CLEANUP_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/V8_ROUND4_1_CLEANUP_REPORT.md)
