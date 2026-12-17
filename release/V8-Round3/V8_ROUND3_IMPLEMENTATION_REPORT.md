# 《论衡 LunHeng》V8.0 Round 3 — 工程实施与全量验证报告

- **分支与工作树**：`feature/v8-round3-competition-excellence`（独立工作树 `v8-round3-worktree`，切出自 V8 Round 2 正式基线 `a1463bb4b36d3b6c181dc624bcb4b6418df26fed`）
- **V7.0.0 保护声明**：`v7.0.0` (`76a39cdc6a256dafab8b361a3153d16f57945e76`)、`release/V7/`、`决赛交付/DEMO-不爱吃冻梨队-论衡.zip`、根目录 V7 Windows 发行物、V8 Round 1 (`73fc8bdd`) 与 V8 Round 2 (`a1463bb4`) 全部 100% 未修改。

---

## 一、六大研发方向落地清单

| 方向 | 核心新增/升级文件 | 实际落地能力 | 实测验证结果 |
|---|---|---|---|
| **A. 真实科研工作流基准与主动误差分析** | `demo/prototype/v8_benchmark_v3.py`<br>`demo/evidence/benchmark/v8_round3_workflow_cases.json`<br>`demo/evidence/benchmark/v8_round3_adversarial_cases.json`<br>`demo/evidence/benchmark/v8_round3_benchmark_receipt.json`<br>`demo/evidence/benchmark/v8_round3_error_analysis.json`<br>`demo/prototype/tests/test_v8_round3_benchmark_and_adversarial.py` | 14 真实+对照科研工作流案例 + 12 对抗场景 + 11 项全指标分层统计（0 分母诚实 `null`）+ 零 `case_id` 硬编码 + 12 项未修改真实引擎主动误差探针（5 项直接在 CC BY 真实论文复现） | `pytest` **34/34 PASS**；Workflow `13/14`（诚实暴露 `V8-WF-02` `FP=1`），Adversarial `12/12`，Combined `25/26` (`F1=0.9655`) |
| **B. 产品交互与阅读器 V3 / 工单 V2 打磨** | `demo/prototype/web/v8_workspace_v3.css`<br>`demo/prototype/web/v8_workspace_v3.js`<br>`demo/prototype/web/navigator.js`<br>`demo/tools/verify_v8_round3_e2e.py` | 阅读器 V3 真实 QASPER/SciFact CC BY 4.0 长论文载入、双栏宽比切换、搜索上下跳命中高亮、结构化 `Table/Figure/p/F1` 徽标、并排 Diff、滚动进度持久恢复；工单 V2 八问题一屏速览 + 11 态释义 + `manuscript_key` 严格隔离；增强型 `Ctrl+K` 命令面板；第 5 标签页完整接入且保 `.v8w-shell` DOM 零闪烁 | Playwright Chromium 真实浏览器 **22/22 PASS**；5 视口 (`1440`/`1280`/`1024`/`768`/`390` px) 均 `0px` 横向溢出；0 非预期控制台错误、0 页面异常、0 HTTP 5xx |
| **C. Agent 轨迹透明化、10 要素解释与 12 幕演示** | `demo/prototype/agent_trace_observability_v3.py`<br>`demo/tools/run_v8_round3_12act_demo.py`<br>`demo/prototype/tests/test_v8_round3_trace_and_demo.py`<br>`demo/prototype/v8_api_bridge.py` / `server.py` / `cli.py` | Agent 轨迹浏览器（Kahn DAG、并行波次、`not_executed` 原因、工具调用、五阶段反证、诚实模型遥测）；10 要素判断面板（`hidden_chain_of_thought_fabricated=False`）；只读文档哈希缓存（加速 **625x–803x**）与增量复核（跳过 37.5% 规则、100% 等价）；12 幕 QASPER 真实论文演示 + 4 种容灾模式 + SHA-256 WAL 账本；3 条新 CLI 子命令 | `pytest` **24/24 PASS**；4/4 模式 × 12 幕 = **48/48 幕 PASS**；3 条 Round 3 CLI 实测均退出码 0 |
| **D. 稳定性长稳、10 操作性能与 11 域安全加固** | `demo/tools/run_v8_round3_stability_perf_sec.py`<br>`demo/prototype/tests/test_v8_round3_security_and_resilience.py`<br>`demo/prototype/v8_api_bridge.py` / `server.py`（修复 `R3-SEC-01/02/03`） | 10 项真实 HTTP/解析操作 P50/P95/Max 基准；7 场景并发长稳压测（35.41s / 2,560 请求 / 0 错误 / 8 并发写 0 锁 / RSS +5.45 MB / 522 条审计链重启完好）；11 域对抗安全测试 + 现场修复 3 项真实漏洞（`R3-SEC-01/02/03`）；1,408 文件 0 密钥泄露 | `pytest` **15/15 PASS**；10/10 性能阈值达标；7/7 压测通过；11/11 安全域通过 |
| **E. 洁净部署与便携运行时验收** | `demo/tools/verify_v8_round3_clean_deploy.py`<br>`release/V8-Round3/*`（15 项正式文档与 `SHA256SUMS.txt`） | 中文+空格隔离路径 12 步洁净部署验证（程序与用户数据分离、停机重启 100% 留存、`app/.local` 零写入）；只读复用 Windows 嵌入式 `LunHeng-Portable/runtime/python.exe` 验证 5/5 兼容性（含纯 stdlib 便携图表解析） | 洁净部署 **12/12 PASS**；Windows 便携运行时 **5/5 PASS** |
| **F. openJiuwen 生态验证与 7 套 Hub 资产** | `demo/tools/audit_v8_round3_ecosystem.py`<br>`release/V8-Round3/ecosystem_hub_packages/`（6 存量 + 1 新增 `scientific-quality-v2-skill.zip`） | 17 文件 `openjiuwen.core` AST+运行时取证、WorkSwarm 与 FastMCP/Native MCP 6/6 对等证明、7 套 Hub ZIP 洁净沙盒自检 PASS、只读核查上游 PR #3731/#3729 与 `jiuwenswarm` | 生态审计 **100% PASS**；7/7 Hub ZIP 沙盒 PASS（诚实标 `Pending Manual Upload`） |

---

## 二、全量跨版本回归汇总（未改动任何历史测试预期）

在 `v8-round3-worktree/demo` 下一次性全量运行 **26 套** 覆盖 V8 Round 3、V8 Round 2、V8 Round 1、V7、V6、V5、CLI 与 MCP 的自动化测试套件：

- **命令**：`pytest prototype/tests/test_v8_round3_*.py prototype/tests/test_v8_*.py prototype/tests/test_v7_*.py prototype/tests/test_v6_*.py prototype/tests/test_v5_*.py prototype/tests/test_cli.py prototype/tests/test_mcp_service.py -q`
- **真实结果**：**`321 passed, 0 failed, 111 subtests passed`**（耗时 `236.51s`，仅含 2 条来自上游 `openjiuwen.core` 自身的 `PydanticDeprecatedSince20` 告警，正是我们提交至上游 Issue #3728 / PR #3729 的真实现场佐证）。
- **视觉与浏览器回归**：Playwright `verify_v8_round3_e2e.py` **22/22 PASS**；且通过人工逐张核查截图主动捕获并现场修复了 2 项 UI 细节问题（切换稿件时补传 `manuscript_key` 防止跨稿件工单混显；10 要素面板 `original_claim.text` 字段映射补齐），修复后重跑截图二次确认 100% 洁净。
