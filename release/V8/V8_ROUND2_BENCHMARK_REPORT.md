# 《论衡 LunHeng》V8.0 Next Generation — Round 2 独立基准评测报告

## 1. 基准体系严格隔离声明

本报告严格区分三套独立基准，**绝不混算、绝不篡改历史基线、绝不将受控小样本通过率包装为开放世界科研准确率**：

| 基准体系 | 用例数 | 运行模式 | 当前状态 | 关联产物 |
|---|---:|---|---|---|
| **V7.0.0 冻结基准（永久不可变）** | 39 | 离线确定性 | 39/39 PASS（未触碰） | `release/V7/V7-Benchmark报告.md` |
| **V8 Round 1 独立基准** | 44 | 离线确定性（0 LLM / 0 外网） | 44/44 PASS（向后兼容未退化） | `release/V8/V8_ROUND1_BENCHMARK_REPORT.md` |
| **V8 Round 2 独立基准（本轮新增）** | **36** | 离线确定性（0 LLM / 0 外网） | **36/36 PASS** | 本报告及 `release/V8/benchmarks/` 回执 |

> **零硬编码反作弊验证**：两套 Round 2 基准均通过单元测试中的**动态用例 ID 变异 + 文本反向变异测试**（`test_zero_denominator_metrics_honestly_return_null_and_dynamic_mutation_proves_no_hardcoding` 与 `test_dynamic_mutation_proves_zero_case_id_hardcoding`），证实所有结论均由通用推理与规则引擎产生，零 `case_id` 分支硬编码。

---

## 2. 基准一：V8 Scientific Quality V2 Benchmark（20 例，5 大学科全覆盖）

- **数据集**: `demo/evidence/benchmark/v8_quality_v2_cases.json`（镜像 `release/V8/benchmarks/v8_quality_v2_cases.json`）
- **实测回执**: `demo/evidence/benchmark/v8_quality_v2_receipt.json`（总耗时 `2608.32 ms`，`llm_called=false`，`network_called=false`）
- **总通过**: **20 / 20 PASS**（TP=15, FP=0, TN=5, FN=0）
- **汇总指标**: Precision=`1.000`, Recall=`1.000`, F1=`1.000`, FPR=`0.000`, FNR=`0.000`, Evidence Coverage=`1.000`, Human Review Rate=`0.750`, Uncertainty Calibration=`0.850`

### 2.1 分学科明细（拒绝单一分数掩盖短板）

| 学科 | 用例数 | PASS | Precision | Recall | F1 | FPR | Evidence Coverage | Human Review Rate | Uncertainty Calibration |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `biomedical`（生物医学） | 4 | 4 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0.750 | 0.750 |
| `clinical`（临床医学） | 4 | 4 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0.750 | 1.000 |
| `engineering_cs`（工程与计算机） | 4 | 4 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0.750 | 0.750 |
| `physical_chem_materials`（物理化学材料） | 4 | 4 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0.750 | 1.000 |
| `social_psych`（社会科学与心理学） | 4 | 4 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 | 0.750 | 0.750 |

> **诚实口径说明**：在 `biomedical`、`engineering_cs`、`social_psych` 三个学科的受控小样本上，`Uncertainty Calibration = 0.750`（未达 1.0），说明规则引擎在中等不确定性分层边界上仍有保守偏高提醒倾向；且无负例分母的子桶按规定诚实返回 `fpr = null`（不以 0.0 误导）。

---

## 3. 基准二：V8 Dynamic Expert Collaboration V2 Benchmark（16 例）

- **数据集**: `demo/evidence/benchmark/v8_expert_collab_cases.json`（镜像 `release/V8/benchmarks/v8_expert_collab_cases.json`）
- **实测回执**: `demo/evidence/benchmark/v8_expert_collab_receipt.json`（总耗时 `6708.11 ms`，均耗时 `419.26 ms/例`）
- **总通过**: **16 / 16 PASS**
- **运行时诚实保证**: `execution_mode="offline_deterministic"`, `actual_model_calls=0`, `actual_tokens=null`, `actual_cost_usd=null`, `external_network_calls=0`, `majority_vote_used=false`, `auto_ticket_closure=false`

### 3.1 八维协同评测指标

| 评测维度 | 通过 / 分母 | 实测得分 | 覆盖场景说明 |
|---|---:|---:|---|
| 专家路由准确性 (`routing_accuracy`) | 11 / 11 | 1.000 | 单专家精准路由、多专家并行、串行依赖、预算裁剪、条件动态升级 |
| 证据支撑率 (`evidence_grounding_rate`) | 16 / 16 | 1.000 | 全部专家输出满足 13 字段契约与逐字原文校验，拦截伪造引文 |
| 伪独立性识别率 (`independence_detection_accuracy`) | 3 / 3 | 1.000 | 同源证据 / 同模型后端不同提示 / 离线确定性共识均强制标为 `独立性未充分确认` |
| 反方审查覆盖率 (`counter_review_coverage`) | 9 / 9 | 1.000 | 高风险与争议任务自动触发 5 阶段独立反证 |
| 误共识阻断率 (`false_consensus_prevention_rate`) | 9 / 9 | 1.000 | 拒绝简单多数投票压倒证据充分的少数异议，完整保留未决分歧 |
| 故障恢复与降级成功率 (`failure_recovery_rate`) | 4 / 4 | 1.000 | 瞬时故障重试恢复、持续失败优雅降级、WAL 断点暂停/恢复 |
| 审计完整性 (`audit_integrity_rate`) | 16 / 16 | 1.000 | DAG 无环校验、WAL 落库、诚实遥测字段齐备 |
| 幂等执行率 (`idempotency_rate`) | 1 / 1 | 1.000 | 相同 `idempotency_key` 重放返回缓存结果且 `duplicate_executions == 0` |

---

## 4. 在线多模型评测状态说明（诚实声明）

- 当前本机已配置 MiniMax DPAPI 受保护密钥，但受先前账户余额不足（HTTP 402）及未配置其他第三方在线模型密钥影响，**本轮未开展在线多模型横向对比评测**。
- 所有离线确定性基准报告均显式标注 `actual_model_calls=0`、`actual_tokens=null`、`actual_cost_usd=null`，绝不以离线规则结果冒充线上大模型能力评测。
