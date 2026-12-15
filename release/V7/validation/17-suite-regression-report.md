# Flagship V7 · 17 套全量回归验证报告（V7 + V6 + V5 + Desktop + CLI/MCP + Security + Ecosystem）

- **执行时间 (UTC)**：`2026-12-15T11:04:23Z` — `2026-12-15T11:09:40Z`（总耗时 **`302.49s` / 5m02s**）
- **运行环境**：`Microsoft Windows 11 家庭版 中文版 10.0.26200 Build 26200` · `Python 3.13.9`（`demo\.venv\Scripts\python.exe -B -X utf8`）· `TCL_LIBRARY / TK_LIBRARY` 指向便携运行时 Tcl/Tk 8.6
- **实际执行命令**：
  ```powershell
  $env:TCL_LIBRARY = (Resolve-Path 'LunHeng-Portable\runtime\tcl\tcl8.6').Path
  $env:TK_LIBRARY = (Resolve-Path 'LunHeng-Portable\runtime\tcl\tk8.6').Path
  cd demo
  .\.venv\Scripts\python.exe -B -X utf8 -m pytest -q prototype/tests/test_v7_multimodal_figure_engine.py prototype/tests/test_v7_cross_paper_evidence.py prototype/tests/test_v7_planner_and_model_eval.py prototype/tests/test_v7_deep_quality_and_knowledge_space.py prototype/tests/test_v7_security_compliance.py prototype/tests/test_v7_full_integration.py prototype/tests/test_evidence_engine.py prototype/tests/test_v6_agent_orchestrator.py prototype/tests/test_v6_benchmark_suite.py prototype/tests/test_v6_workspace_and_templates.py prototype/tests/test_v6_security_and_injection.py prototype/tests/test_v6_full_integration.py prototype/tests/test_v5_cli_mcp_parity.py prototype/tests/test_desktop_web.py prototype/tests/test_desktop_interaction_stability.py prototype/tests/test_connector_probe.py prototype/tests/test_ecosystem_hub_api.py
  ```
- **原始日志留档**：`release/V7/validation/17-suite-regression-raw.log`
- **总结论**：**`143 passed, 0 failed, 0 skipped, 0 blocked`（附 95 个 subtests 全数通过，退出码 `0`）**；14 条告警均为上游三方包（`openjiuwen` Pydantic v2 / SQLAlchemy 弃用提醒及 `pysbd` 转义提示），无代码缺陷。

## 逐套测试统计矩阵

| 测试套件 | 总用例 | PASS | FAIL | SKIP | BLOCKED | 结果 |
|---|---:|---:|---:|---:|---:|---|
| `prototype/tests/test_v7_multimodal_figure_engine.py` | 14 | 14 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v7_cross_paper_evidence.py` | 18 | 18 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v7_planner_and_model_eval.py` | 9 | 9 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v7_deep_quality_and_knowledge_space.py` | 14 | 14 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v7_security_compliance.py` | 12 | 12 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v7_full_integration.py` | 5 | 5 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_evidence_engine.py` | 9 | 9 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v6_agent_orchestrator.py` | 11 | 11 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v6_benchmark_suite.py` | 5 | 5 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v6_workspace_and_templates.py` | 8 | 8 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v6_security_and_injection.py` | 10 | 10 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v6_full_integration.py` | 4 | 4 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_v5_cli_mcp_parity.py` | 6 | 6 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_desktop_web.py` | 2 | 2 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_desktop_interaction_stability.py` | 1 | 1 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_connector_probe.py` | 9 | 9 | 0 | 0 | 0 | PASS |
| `prototype/tests/test_ecosystem_hub_api.py` | 6 | 6 | 0 | 0 | 0 | PASS |
| **合计（17 套）** | **143** | **143** | **0** | **0** | **0** | **PASS (100%)** |

## 兼容性与专项验证说明

1. **V5 / V6 零退化**：`test_v5_cli_mcp_parity.py`（6/6）、`test_evidence_engine.py`（9/9）、`test_v6_agent_orchestrator.py`（11/11）、`test_v6_benchmark_suite.py`（5/5）、`test_v6_workspace_and_templates.py`（8/8）、`test_v6_security_and_injection.py`（10/10）、`test_v6_full_integration.py`（4/4）全部零修改通过。
2. **桌面点击防闪烁根因复验**：`test_desktop_web.py`（2/2）与 `test_desktop_interaction_stability.py`（1/1，含 21 subtests）验证通过。
3. **BENCH-10/12/13 通用泛化复验**：`test_v7_planner_and_model_eval.py`（9/9）同时验证了 15 例冻结集 `15/15` + WAL 恢复 `5/5 (100%)`、源码零案例 ID 硬编码扫描、未见过新稿件泛化测试、隐私外传拦截及 `HTTP 402 -> blocked_insufficient_balance` 诚实分类。
4. **注意边界**：上述 143 项回归为本地零密钥/可控测试；真实在线 LLM 评测因本机 MiniMax 账户实测返回 `HTTP 402 insufficient_balance_error` 单独归类为外部条件阻塞（见在线评测报告），未混入本表伪装通过。
