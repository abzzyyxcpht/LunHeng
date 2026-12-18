# 《论衡 LunHeng》V8.0 Round 4 — Benchmark V4 评测报告

- **评测引擎**：`demo/prototype/v8_benchmark_v4.py`（案例集 `demo/evidence/benchmark/v8_round4_benchmark_v4_cases.json`）
- **原始机读回执**：`release/V8-Round4/validation/v8-round4-benchmark-v4-receipt.json`（与 `demo/evidence/benchmark/v8_round4_benchmark_v4_receipt.json` 一致）
- **自动化回归测试**：`demo/prototype/tests/test_v8_round4_ea_fixes_and_benchmark_v4.py`（**29/29 PASS**）
- **执行环境边界**：`execution_mode = offline_deterministic`，`llm_called = false`，`network_called = false`，`actual_model_calls = 0`，`actual_tokens = null`，`actual_cost_usd = null`，`zero_case_id_hardcoding = true`，`frozen_v3_artifacts_unmodified = true`

---

## 1. 历史基准保护与分层总览

V8 Round 3 全部 4 份冻结基准资产原封未动（SHA-256 逐一校验通过）：
- `v8_round3_workflow_cases.json`：`d239c25728a26d7b006d50f56f4881c2b8dab64a7dd2dee564a8db133fef131b`
- `v8_round3_adversarial_cases.json`：`5e446afbd4fd6f0fe7859ed909a50ed410a4c7b80f12b1ef7db1b67106a72d9d`
- `v8_round3_benchmark_receipt.json`：`d01db1cc8db06d218577106d712e936f24dfdaa6a3928448097792f7eba31a0a`
- `v8_round3_error_analysis.json`：`e8c9841ae3290136162ce5b530a84038319a2f9e545c5392c4257e3a1c09d47e`

Benchmark V4 共覆盖 **48 个评测案例**、全部 **5 大学科**、全部 **14 个科研工作流阶段**，严格区分“冻结 V3 修复前基线”、“V3 修复后重放”、“12 项 EA 回归集”、“10 项 V4 新增难题集”与“真实论文 vs 合成对照”分层：

| 评测分层 | 案例数 | 通过数 | Pass Rate | TP / FP / TN / FN | Precision | Recall | F1 | FPR | FNR |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| **V3 冻结基线（修复前 · Workflow 14）** | 14 | 13 | 92.86% | 7 / 1 / 6 / 0 | 0.8750 | 1.0000 | 0.9333 | 0.1429 | 0.0000 |
| **V3 冻结基线（修复前 · Combined 26）** | 26 | 25 | 96.15% | 14 / 1 / 11 / 0 | 0.9333 | 1.0000 | 0.9655 | 0.0833 | 0.0000 |
| **V3 修复后重放（Workflow 14）** | 14 | **14** | **100.0%** | 7 / 0 / 7 / 0 | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |
| **V3 修复后重放（Adversarial 12）** | 12 | **12** | **100.0%** | 7 / 0 / 5 / 0 | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |
| **V3 修复后重放（Combined 26）** | 26 | **26** | **100.0%** | 14 / 0 / 12 / 0 | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |
| **Round 4 新增：12 项 EA 回归集** | 12 | **12** | **100.0%** | 2 / 0 / 10 / 0 | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |
| **Round 4 新增：10 项 V4 高难案例** | 10 | **10** | **100.0%** | 6 / 0 / 4 / 0 | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |
| **V4 合并总集（48 案例）** | **48** | **48** | **100.0%** | **22 / 0 / 26 / 0** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** |

---

## 2. 11 项强制科研指标明细（零分母诚实返回 `null`）

| 指标 | V3 冻结基线 (26) | V3 修复后重放 (26) | EA 回归 12 | V4 新增难题 10 | V4 总集 (48) |
|---|---:|---:|---:|---:|---:|
| Precision | 0.9333 | 1.0000 | 1.0000 | 1.0000 | **1.0000** (22/22) |
| Recall | 1.0000 | 1.0000 | 1.0000 | 1.0000 | **1.0000** (22/22) |
| F1 | 0.9655 | 1.0000 | 1.0000 | 1.0000 | **1.0000** |
| FPR | 0.0833 | **0.0000** | 0.0000 | 0.0000 | **0.0000** (0/26) |
| FNR | 0.0000 | 0.0000 | 0.0000 | 0.0000 | **0.0000** (0/22) |
| Evidence Coverage | 1.0000 | 1.0000 | 1.0000 | 1.0000 | **1.0000** (48/48) |
| Citation Grounding | 1.0000 | 1.0000 | 1.0000 (3/3) | 1.0000 (8/8) | **1.0000** (29/29) |
| Independent Review Coverage | 1.0000 | 1.0000 | `null` (0/0) | 1.0000 (2/2) | **1.0000** (13/13) |
| False Consensus Rate | 0.0000 | 0.0000 | `null` (0/0) | 0.0000 (0/4) | **0.0000** (0/21) |
| Human Review Rate | 0.9615 | 0.9615 | 0.8333 (10/12) | 1.0000 (10/10) | **0.9375** (45/48) |
| Uncertainty Calibration | 1.0000 | 1.0000 | 0.9167 (11/12) | 1.0000 (10/10) | **0.9792** (47/48) |

> **关键改善（量化对比）**：
> - V3 Workflow 14 真实公开论文分层（`real_open_access_paper`，含 SciFact/QASPER/arXiv）：FPR 由 **`0.3333` (1/3) 降至 `0.0000` (0/3)**，Pass Rate 由 **66.67% 提升至 100.0%**。
> - V3 Combined 26：FPR 由 **`0.0833` 降至 `0.0000`**，F1 由 **`0.9655` 提升至 `1.0000`**。
> - 主动错误分析探针：真实算法弱点由 **`12 / 12` 降至 `0 / 12`**。

---

## 3. 真实公开论文 vs 合成对照分层 & 5 学科分层

- **真实开放许可论文全集（`real_papers_all`，共 12 例：9 例纯公开论文 + 3 例受控探针真论文）**：**12/12 PASS (100%)**，`TP=4, FP=0, TN=8, FN=0`，`Precision=1.0, Recall=1.0, F1=1.0, FPR=0.0, Uncertainty Calibration=1.0`。
- **合成受控案例（`synthetic_controlled`，共 36 例）**：**36/36 PASS (100%)**，`TP=18, FP=0, TN=18, FN=0`，清晰标注 `synthetic_controlled`，绝不冒充真实同行评审论文。
- **5 大学科全覆盖（V4 总集 48 例）**：
  - `biomedical`：5/5 PASS
  - `clinical`：14/14 PASS
  - `engineering_cs`：20/20 PASS
  - `physical_chem_materials`：4/4 PASS
  - `social_psych`：5/5 PASS

---

## 4. 诚实评测边界声明

1. **有限基准 ≠ 开放世界 100% 准确率**：48 个离线案例（加历史 V7 39 + V8 R1 44 + V8 R2 36）用于验证规则精度、证据锚定与不变量回归，不代表任意未见学科、复杂扫描版 PDF 或真实期刊审稿的开放世界准确率。
2. **离线确定性轨道**：本报告全部结果均在 `llm_called = false`、`network_called = false` 条件下测得，在线大模型能力需在外部 API 凭据就绪后独立评测。
