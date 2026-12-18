# 《论衡 LunHeng》V8.0 Round 4.1 — 最终全量回归与多维度质量测试报告

- **执行环境**：`Windows-11-10.0.26200-SP0` (`AMD64`)，Python `3.13.9`，`openjiuwen 0.1.19.post2`，`workswarm 0.2.7`
- **全量回归机读回执**：[`v8-round4-1-full-regression-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/v8-round4-1-full-regression-receipt.json)
- **执行方式**：低内存、低优先级（`BELOW_NORMAL_PRIORITY_CLASS`）分批单进程执行，8 套 Tkinter/WebView2 桌面测试按文件独立隔离（避免 Windows Tcl 同进程多窗口 `0x80000003`），**未修改任何历史测试预期**。
- **总览结论**：**112/112 套件、1,252/1,252 用例全部 PASS（0 FAIL / 0 SKIP / 0 ERROR）**

---

## 1. 全仓库跨版本自动化回归汇总（112 套件 / 1,252 用例）

| 归属代际 / 组别 | 套件数 | 通过套件 | PASS | FAIL | SKIP | ERROR | 状态 |
|---|---:|---:|---:|---:|---:|---:|---|
| **V8 Round 4 + 上游候选补丁** | 5 | 5 | 64 | 0 | 0 | 0 | **PASS** |
| **V8 Round 3（Benchmark V3 / 轨迹 / 容灾安全）** | 3 | 3 | 73 | 0 | 0 | 0 | **PASS** |
| **V8 Round 2（科研质量 V2 / 专家反证 V2 / 工单 V2）** | 4 | 4 | 47 | 0 | 0 | 0 | **PASS** |
| **V8 Round 1（开放数据 / 多模态 V2 / 跨论文 V2）** | 4 | 4 | 51 | 0 | 0 | 0 | **PASS** |
| **V7 Flagship（多模态 / 跨论文 / 知识空间 / 规划器）** | 6 | 6 | 72 | 0 | 0 | 0 | **PASS** |
| **V6 Flagship（证据智能 / 编排器 / 安全 / 模板）** | 5 | 5 | 38 | 0 | 0 | 0 | **PASS** |
| **V5 Flagship（CLI/FastMCP/Native MCP 对等 / 视觉规范）** | 2 | 2 | 14 | 0 | 0 | 0 | **PASS** |
| **Core / CLI / MCP / 8 套桌面 Tkinter & WebView2 套件** | 83 | 83 | 893 | 0 | 0 | 0 | **PASS** |
| **总计（ALL）** | **112** | **112** | **1,252** | **0** | **0** | **0** | **100% PASS** |

> 说明：由于本轮补强了 `demo/prototype/jiuwen_swarm.py` 对打包版 `runtime/python.exe` 与跨 worktree `demo/.workswarm-venv` 的自动探测，原跨 worktree 环境下会被跳过的 WorkSwarm 用例（`test_agentic_swarm_flow.py`）亦已转为真实通过，实现全仓库 **0 SKIP**。

---

## 2. 专项深度验证矩阵（机读回执全量追溯）

| 专项验证维度 | 验证脚本 / 套件 | 核心指标与实测结果 | 机读回执 |
|---|---|---|---|
| **Windows 11 实机洁净发行验收** | `verify_v8_round4_windows_release.py` | Suite A 免安装中文空格路径 + 原生 `论衡.exe` + 全流程 + 重启 + 端口冲突；Suite B NSIS 安装/重启/卸载零残留 + 9 DB 逐字节保留；Suite B.2 重装读旧数据；Suite C `26,884` 条目 0 密钥/0 缓存/0 路径泄露 | `validation/v8-round4-windows-release-receipt.json` |
| **长期运行数字主体深度认证** | `verify_v8_round4_1_long_task_hardening.py` | 9/9 FSM 全态实测；12 并发 12×200；**真机 OS 强杀**（PID `50912`→`77140`）SQLite WAL `integrity_check=ok` 零重复恢复（`duplicate_executions=0`）；14 项状态驱动跟进；A/B 回归门禁与作者独占 403 门禁 | `Final-Certification/v8-round4-1-long-task-cert-receipt.json` |
| **Benchmark V4 独立反作弊审计** | `audit_v8_round4_1_benchmark_integrity.py` | **48/48 PASS**（V3 14+12 复跑 FPR `0.1429→0.0`，12 项 EA 历史弱点回归，10 项 V4 新难题）；6 核心引擎静态扫描 0 case-ID 硬编码；动态随机 UUID 稳定；正文变异精准翻转；4 份冻结 V3 文件 SHA-256 完整；0 处零分母违规 | `Final-Certification/v8-round4-1-benchmark-audit-receipt.json` |
| **Playwright 6 标签 × 5 视口 E2E** | `verify_v8_round4_e2e.py` | **19/19 PASS**；`1440/1280/1024/768/390px` 水平溢出均为 `0px`；外层 `.v8w-shell` 零闪烁；0 控制台错误 / 0 页面错误 / 0 HTTP 5xx | `validation/v8-round4-e2e-receipt.json` |
| **安全加固 13 域实弹对抗测试** | `run_v8_round4_perf_sec_stability.py` | **13/13 PASS**：恶意 PDF/DOCX/ZIP 炸弹、Prompt Injection 7 命中不自动关单、SSRF/302 重定向、XXE、恶意 SVG、路径穿越、跨项目隔离、密钥泄露扫描（1,433 文件 0 泄露）、外发隐私门禁、环回安全、长任务防篡改触发器与 403、模型适配器 0 泄露 | `validation/v8-round4-security-receipt.json` |
| **10 项交互性能基线** | `run_v8_round4_perf_sec_stability.py` | **10/10 低于人体工学 P95 阈值**（启动 P95 `416.29 ms`、首页 `52.25 ms`、12 页真实 PDF 导入 `1,062.04 ms`、全文检索 `13.40 ms`、证据定位 `0.04 ms`、建工单 `32.53 ms`、专家路由 `21.80 ms`、修订复核 `325.75 ms`、报告生成 `122.96 ms`） | `validation/v8-round4-performance-receipt.json` |
| **高并发稳定性与恢复压测** | `run_v8_round4_perf_sec_stability.py` | **7/7 PASS**：6 并发线程 35.21s 压测 `1,634` 请求（`44.7 req/s`），`0` 错误、`0` `database is locked`、RSS `+19.44 MB`、线程增量 `0`、句柄 `283→280`、重启后 5 项目 368 工单 SHA-256 审计链全过 | `validation/v8-round4-stability-receipt.json` |
| **异构模型适配器与容灾降级** | `model_resilience_v4.py` | **21/21 pytest** + **9/9 供应商契约** + **10/10 故障场景 PASS**（HTTP 402 正确分类外部计费阻塞、429 有界退避重试、断网与空响应降级）；在线多模型对比诚实标记 **`Pending External API Credentials`**（`0` 调用 / `$0.00`） | `validation/v8-round4-model-eval-receipt.json` |
| **openJiuwen 7 套 Hub 资产洁净沙箱** | `audit_v8_round4_ecosystem.py` | **7/7 ZIP 沙箱 `exit=0` PASS**，0 密钥 / 0 本地路径 / 0 缓存残留；上游 PR 实时核验 + `ToolBudgetAuditRail` 4/4 pytest PASS | `validation/v8-round4-ecosystem-receipt.json` |

---

## 3. 历史不可变基线零侵扰声明

- **V7.0.0**（Tag `v7.0.0`，Commit `76a39cdc6a256dafab8b361a3153d16f57945e76`）、V7 `SHA256SUMS.txt`（360/360）及官方比赛包 `DEMO-不爱吃冻梨队-论衡.zip`（`51b74607...`）**零改动**。
- **V8 Round 1**（`73fc8bdd`）、**V8 Round 2**（`a1463bb4`）、**V8 Round 3**（`37ec5ae1`，35/35 SHA-256）**零改动**。
