# 《论衡 LunHeng》V8.0 Round 4 — 性能与持续稳定性实测报告

- **实测脚本**：`demo/tools/run_v8_round4_perf_sec_stability.py`
- **原始机读回执**：
  - 性能基线：`release/V8-Round4/validation/v8-round4-performance-receipt.json`
  - 持续稳定性压测：`release/V8-Round4/validation/v8-round4-stability-receipt.json`
- **测试宿主机**：Windows 11 (`10.0.26200-SP0`, AMD64, 32 logical cores, 15.73 GB RAM, CPython 3.13.9)
- **执行边界**：`offline_deterministic = true`，`llm_calls = 0`，`external_network_calls = 0`，全部针对真实本地 `ThreadingHTTPServer`、真实公开论文 PDF（QASPER 12 页 524 KB / SciFact 17 页）与真实 SQLite WAL 数据库测得。

---

## 1. 十项核心操作真实耗时基线（10/10 低于人体工学 P95 阈值）

`slow_operations_exceeding_ergonomic_p95 = []`（0 项超标）：

| # | 操作项 | 样本数 `n` | Min (ms) | Mean (ms) | **P50 (ms)** | **P95 (ms)** | Max (ms) | P95 阈值 (ms) | 状态 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `app_startup`（服务启动 + 首次 `/api/health`） | 6 | 166.46 | 262.73 | **238.46** | **416.29** | 469.67 | 500.0 | PASS |
| 2 | `homepage_load`（`/` + 3 份核心 JS/CSS，384.5 KB） | 25 | 13.30 | 26.03 | **17.85** | **52.25** | 68.61 | 150.0 | PASS |
| 3 | `paper_import`（QASPER 12 页 PDF `524 KB`） | 8 | 613.51 | 852.97 | **837.72** | **1062.04** | 1066.35 | 1500.0 | PASS |
| 4 | `paper_parse`（QASPER 12p + LaTeX 解析） | 10 | 751.92 | 899.98 | **880.30** | **1129.87** | 1179.76 | 1200.0 | PASS |
| 5 | `fulltext_search`（60 段归档全文检索） | 40 | 7.92 | 10.71 | **9.91** | **13.40** | 34.22 | 100.0 | PASS |
| 6 | `evidence_locate`（可解释证据卡 + 逐字坐标锚定） | 30 | 0.03 | 0.03 | **0.03** | **0.04** | 0.13 | 50.0 | PASS |
| 7 | `ticket_create`（工单落库 + SHA-256 链校验） | 25 | 14.75 | 23.45 | **18.09** | **32.53** | 136.06 | 100.0 | PASS |
| 8 | `expert_routing`（动态专家 DAG 路由 + Kahn 校验） | 25 | 1.43 | 62.39 | **2.59** | **21.80** | 1438.39 | 100.0 | PASS |
| 9 | `revision_targeted_recheck`（增量修订定向复核闭环） | 12 | 199.49 | 255.51 | **254.46** | **325.75** | 347.82 | 500.0 | PASS |
| 10 | `report_generation`（10 维分析 + Markdown 报告） | 20 | 87.28 | 108.56 | **98.69** | **122.96** | 256.39 | 300.0 | PASS |

---

## 2. 持续多线程并发稳定性、重启持久化与 WAL 零重复压测（7/7 PASS）

- **压测总时长**：`42.83 s`（含 35s 多线程持续并发压测 + 进程重启恢复 + 60 段长文 + SciFact 17 页 PDF 导入 + WAL 中断续跑）
- **总 HTTP 请求数**：**`1,634`**（HTTP 200：`1,633`；预期安全拦截 HTTP 403：`1`）
- **错误与异常数**：**`0`**（`error_count = 0`、`database_is_locked_errors = 0`、`duplicate_executions = 0`）
- **全库审计链校验**：`all_sha256_audit_chains_valid = true`
- **并发请求延迟**：Mean `130.72 ms` · P50 `65.22 ms` · P95 `459.02 ms` · Max `4254.48 ms`
- **内存与句柄健康度（Win32 `GetProcessMemoryInfo` / `GetProcessHandleCount` 实测）**：
  - 初始 RSS `239.97 MB` → 结束 RSS `259.41 MB`（净增 `+19.44 MB`，峰值 `262.09 MB`，稳定收敛）
  - 活跃线程数：`1 -> 1`（净增量 `0`，无线程泄漏）
  - OS 句柄数：`283 -> 280`（净增量 `-3`，无句柄泄漏）

> **历史长稳参考**：V7.0.0 正式版已完成 `1,815.59 s`（30.26 分钟）`5,311` 次请求 `0` 错误长稳验证；本轮 V8 Round 4 在不篡改 V7 证据的基础上，对 Round 4 新增长期任务与 EA 修复后代码执行了上述高并发压测，7/7 场景零故障通过。
