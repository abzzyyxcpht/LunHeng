# 《论衡 LunHeng》V8 Round 4.1 — Benchmark V4 与科研可信度独立审计报告

- **独立审计脚本**：`demo/tools/audit_v8_round4_1_benchmark_integrity.py`
- **审计机读回执**：`release/V8-Round4/Final-Certification/v8-round4-1-benchmark-audit-receipt.json`
- **审计时间（UTC）**：`2026-12-18T08:40:28Z`（耗时 `9,647.91 ms`）
- **审计结论**：**`all_passed = true`**

---

## 1. 15 项独立反作弊与科研可信度核验清单

| 核验维度 | 审计方法 | 实测结果 |
|---|---|---|
| 1. 48 案例真实性与唯一性 | 遍历 `v8_round3_workflow_cases.json` (14) + `v8_round3_adversarial_cases.json` (12) + `v8_round4_benchmark_v4_cases.json` (12 EA + 10 Hard) | **48 / 48 唯一存在**（0 重复 ID） |
| 2. 预期与实现严格分离 | 全部预期标签保存在外部只读 JSON，与 `prototype/*.py` 分离 | **PASS** |
| 3. 静态零硬编码扫描 | 对全部 6 个核心引擎（`scientific_quality_v2.py`、`deep_quality_engine.py`、`multimodal_figure_v2.py`、`cross_paper_network_v2.py`、`expert_collaboration_v2.py`、`engine.py`）扫描案例 ID 正则 | **`0` 命中**（`zero_case_id_hardcoding = true`） |
| 4. 动态 ID 随机化测试 | 将正例与负例 `case_id` 替换为随机 UUID 后实时调用 `evaluate_v4_case` | 正/负例判定均 **100% 稳定不变** |
| 5. 动态内容变异翻转测试 | 篡改洁净负例 `REG-R3-EA05` 的 `P6`（去掉非因果免责声明并注入无限定因果断言） | 实时判定由 `False (TN)` **翻转为 `True (TP)`** |
| 6. 历史失败案例完整保留 | SHA-256 逐一核验 4 份冻结 Round 3 资产，验证 V3 修复前 `13/14`（`V8-WF-02` FP）及 `12/12` 初始 EA 弱点完整留存 | **4/4 SHA-256 匹配**，未删改任何历史失败记录 |
| 7. 零分母严格输出 `null` | 递归遍历 `v8_round4_benchmark_v4_receipt.json` 全部总体/学科/来源/优先级分层 | **`0` 违规**（`strict_null_compliant = true`） |
| 8. 五大学科与 14 阶段覆盖 | 核验 `biomedical`、`clinical`、`engineering_cs`、`physical_chem_materials`、`social_psych` 与阶段 1–14 | **5/5 学科、14/14 阶段全覆盖** |
| 9. 低质量 PDF / 跨论文冲突 / 修订失效 / 模型 403 越权 | 覆盖真实 `pypdf` 抽取的 SciFact/QASPER PDF、反 p 值二分谬误跨论文比较、修订影响传播与 `EpistemicPermissionError (403)` | **全部实测通过** |

---

## 2. 关键案例人工抽样复核记录（6 例跨学科与真实论文抽检）

| 案例 ID | 学科 | 来源类型 | 预期 / 预测 | 人工复核证据与认识论边界摘要 |
|---|---|---|---|---|
| `REG-R3-EA01` | `engineering_cs` | `real_open_access_paper` (SciFact EMNLP 2020 CC BY 4.0) | `False / False` (PASS) | 准确识别 `engineering_cs (22.0)` / `ml_benchmark (32.0)`；`0/8` 规则误判 `not_applicable`；不再被示例区单次 `systematic review` 误导。 |
| `REG-R3-EA04` | `engineering_cs` | `real_open_access_paper` | `False / False` (PASS) | 科学计数法 p 值准确解析为 `[0.001]`，`conflict_count=0`，未报告 CI 诚实标为 `not_reported`。 |
| `REG-R3-EA11` | `clinical` | `synthetic_controlled` | `False / False` (PASS) | OR 1.45 vs 1.45 且 95% CI `[1.02, 2.06]` 与 `[0.98, 2.14]` 重叠时，正确判为 `indeterminate`（`precision_difference_detected=True`），消除 p 值二分谬误。 |
| `REG-R3-EA12` | `engineering_cs` | `real_open_access_paper` | `False / False` (PASS) | ASCII 与 PDF Unicode 连字引文均精确锚定原文坐标 `[182, 225]`，同时虚构引文被严格拦截为 `span_unbound`。 |
| `V8-V4-01` | `engineering_cs` | `synthetic_controlled` | `True / True` (PASS) | 准确检出患者级数据泄漏（`ECS-LEAK-001`）与分组求和错算（`subgroup_n_sum_consistency`），不误报 `p=2.1×10^-4` 与临床 `baseline` 词；`independent_review_executed=True`，`predicts_acceptance=False`。 |
| `V8-V4-09` | `physical_chem_materials` | `synthetic_controlled` | `False / False` (PASS) | 多专家分歧被保留为 `disputed_preserved`（`majority_vote_used=False`），同源独立性诚实标为 `独立性未充分确认`（`independent_consensus_allowed=False`），强制 `requires_human_review=True`。 |

---

## 3. 诚实边界声明

48 例离线确定性 Benchmark V4 证明了系统在规则精度、逐字锚定、跨论文冲突区分与防退化回归上的工程可靠性，**绝不据此宣称开放世界任意未见论文的 100% 准确率**。
