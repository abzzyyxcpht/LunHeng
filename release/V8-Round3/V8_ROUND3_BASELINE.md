# 《论衡 LunHeng》V8.0 Next Generation — Round 3 基线审计报告

- **审计时间**: 2026-12-17
- **Round 3 独立工作树**: `v8-round3-worktree/`
- **Round 3 独立分支**: `feature/v8-round3-competition-excellence`（从 V8 Round 2 正式提交 `a1463bb4b36d3b6c181dc624bcb4b6418df26fed` 洁净切出）

---

## 1. 不可变历史基线逐项核实

| 基线阶段 | 分支 / 标签 | 实测 Git Commit | 核验状态 |
|---|---|---|---|
| **V7.0.0 正式封版** | Tag `v7.0.0` (`main`) | `76a39cdc6a256dafab8b361a3153d16f57945e76` | ✅ 100% 不可变 |
| **V7.0.0 发行资产校验** | `release/V7/SHA256SUMS.txt` | **360 / 360 PASS (`bad=0`)** | ✅ 完好 |
| **V7.0.0 竞赛正式提交包** | `决赛交付/DEMO-不爱吃冻梨队-论衡.zip` | SHA-256 `51b74607c2283b47feebf76380c48886252874616cfabc6f3d97160fac37c577` | ✅ 一致 |
| **V8 Round 1** | `feature/v8-next-generation` | `73fc8bddee7108b3b5946b945ebf244dfc985224` | ✅ 完整保留 |
| **V8 Round 2** | `feature/v8-round2` (`v8-worktree/`) | `a1463bb4b36d3b6c181dc624bcb4b6418df26fed` | ✅ 完整保留 |
| **V8 Round 3 起点** | `feature/v8-round3-competition-excellence` (`v8-round3-worktree/`) | 起点 `a1463bb4b36d3b6c181dc624bcb4b6418df26fed` | ✅ 独立隔离 |

---

## 2. 已有独立评测基准资产边界（Round 3 绝不混算）

| 基准体系 | 用例数 | 当前基线状态 |
|---|---:|---|
| V7.0.0 冻结基准 | 39 | 39/39 PASS（永久不动） |
| V8 Round 1 独立基准（开放科研 16 + 多模态 V2 14 + 跨论文网络 V2 14） | 44 | 44/44 PASS（向后兼容保留） |
| V8 Round 2 独立基准（科研质量 V2 20 + 动态专家协作 V2 16） | 36 | 36/36 PASS（保留不变） |
| **V8 Round 3 全新真实科研工作流与对抗基准（本轮新增）** | 独立建库 | 见 `V8_ROUND3_BENCHMARK_REPORT.md` 与 `V8_ROUND3_ERROR_ANALYSIS.md` |

---

## 3. 本机工具链与既有合法公开论文/生态资产清单

- **Windows 原生构建工具链**: `gcc` / `windres` / `makensis` 均已在本机 `D:\edge\w64devkit\w64devkit\bin\` 就绪。
- **既有合法公开科研论文资产（CC BY 4.0 / arXiv Open Access）**:
  - `demo/prototype/data/public_papers/2021.naacl-main.365.pdf`（QASPER, ACL Anthology, CC BY 4.0, 12 页, 50,374 字符）
  - `demo/prototype/data/public_papers/2020.emnlp-main.609.pdf`（SciFact, ACL Anthology, CC BY 4.0, 17 页, 60,092 字符）
  - `demo/prototype/data/real_sources/` 下 8 篇公开 arXiv 论文源码与归因清单（`dev` 4 篇 + `holdout` 4 篇）
  - `demo/evidence/open_research/` 下真实 OpenAlex / Crossref / arXiv / PMC OA 溯源快照
- **既有六类 openJiuwen Agentic Hub 生态资产包**: 位于 `demo/evidence/ecosystem/hub_packages/`（`research-source-audit.zip`, `verbatim-evidence-rail-plugin.zip`, `evidence-gated-review-swarm.zip`, `academic-citation-connector.zip`, `scientific-reproducibility-expert.zip`, `research-audit-expert-team.zip`）。

---

## 4. Round 3 并行研发文件所有权隔离表

| 主线 | 负责实体 | 独占写入文件范围 |
|---|---|---|
| **方向 A（Benchmark V3 + 对抗 + 错误分析）** | Subagent 1 | `v8_benchmark_v3.py`, `v8_round3_{workflow,adversarial}_cases.json`, `v8_round3_{benchmark_receipt,error_analysis}.json`, `test_v8_round3_benchmark_and_adversarial.py` |
| **方向 C 后端（Agent 轨迹 + 10 要素解释 + 12 幕真实演示）** | Subagent 2 | `agent_trace_observability_v3.py`, `tools/run_v8_round3_12act_demo.py`, `test_v8_round3_trace_and_demo.py`, `validation/v8-round3-12act-demo-receipt.json` |
| **方向 D（稳定性 + P50/P95/Max 性能 + 11 项安全）** | Subagent 3 | `tools/run_v8_round3_stability_perf_sec.py`, `test_v8_round3_security_and_resilience.py`, `validation/v8-round3-{performance,stability,security}-receipt.json` |
| **方向 E + F（洁净部署 + Windows 便携验证 + openJiuwen 生态）** | Subagent 4 | `tools/verify_v8_round3_clean_deploy.py`, `tools/audit_v8_round3_ecosystem.py`, `validation/v8-round3-{clean-deploy,ecosystem}-receipt.json`, `release/V8-Round3/ecosystem_hub_packages/` |
| **方向 B + C 前端打磨 + 全栈集成 + E2E + 最终文档与封版** | Main Coordinator | `v8_api_bridge.py`, `server.py`, `cli.py`, `web/v8_workspace_v3.{js,css}`, `web/navigator.js`, `tools/verify_v8_round3_e2e.py`, 全部 15 份 `release/V8-Round3/` 最终交付文件与 `SHA256SUMS.txt` |
