# 《论衡 LunHeng》V8.0 Round 3 — 科研工作流与对抗基准评测报告 (Benchmark V3)

- **评测模块**：`demo/prototype/v8_benchmark_v3.py`
- **完整原始回执**：`demo/evidence/benchmark/v8_round3_benchmark_receipt.json`
- **自动化测试验证**：`demo/prototype/tests/test_v8_round3_benchmark_and_adversarial.py`（**34/34 PASS**，离线 0 LLM / 0 外网）
- **历史评测隔离说明**：本 Benchmark V3 为 Round 3 全新独立验证体系，与历史 V7（39 例）、V8 Round 1（44 例）、V8 Round 2（36 例）严格分开统计与存放，不混算、不覆盖、不修改历史测试预期。

---

## 一、数据集构成、来源合规与防过拟合保障

### 1.1 案例分层构成（共 26 个独立案例）

| 套件分层 | 案例数 | 来源类型标注 | 覆盖说明 |
|---|---:|---|---|
| **Workflow — 未修改真实开源论文** | 3 | `real_open_access_paper` | QASPER PDF（`2021.naacl-main.365.pdf`，CC BY 4.0）、SciFact PDF（`2020.emnlp-main.609.pdf`，CC BY 4.0）、SciFact LaTeX 留出集（`2004-14974/original.zip`，CC BY 4.0） |
| **Workflow — 真实开源论文 + 受控探针/修复版** | 3 | `real_paper_with_controlled_probe` | QASPER LaTeX（`2105-03011`）、ARIES LaTeX（`2306-12587`，CC BY 4.0）、PaperQA2 LaTeX（`2409-13740`，CC BY-SA 4.0），附受控审计缺陷与修订修复对 |
| **Workflow — 受控合成跨学科正/负例** | 8 | `synthetic_controlled` | 显式标注合成来源，覆盖 `clinical`、`biomedical`、`physical_chem_materials`、`social_psych` 4 大学科各 1 正例 + 1 负例 |
| **Adversarial 12 对抗性场景套件** | 12 | `ADV-01`–`ADV-12` | 全面覆盖 12 类高难度边缘与容错退化场景 |
| **总计** | **26** | **全量 SHA-256 哈希可追溯** | 覆盖全部 **5 大学科** 与全部 **14 个完整科研工作流阶段** |

### 1.2 零硬编码与反作弊验证

1. **静态源码检查**：正则校验确认 `v8_benchmark_v3.py` 中不存在任何硬编码 `V8-WF-\d{2}` 或 `ADV-\d{2}` 分支。
2. **动态 ID 随机化测试**：将 `V8-WF-07` 与 `ADV-02` 的 `case_id` 随机改写为 `MUT-RANDOM-*` 后重跑，真实引擎输出的 `predicted_defect`、`defect_signals` 与 `evidence` 完全一致。
3. **内容变异翻转测试（3 项）**：
   - 向干净临床 RCT 负例注入越界 `p = 1.42` → 引擎判定从 `False` 翻转为 `True`；
   - 修复 `ADV-02` 图文数值冲突（`89.0%` → `52.0%`）→ 引擎判定从 `True` 翻转为 `False`；
   - 将 `ADV-05` 伪造引文替换为原文真实句子 → 判定从 `True` 翻转为 `False` 且 `verified_quotes_count = 1`。
4. **运行保证**：`execution_mode=offline_deterministic`，`llm_called=False`，`actual_model_calls=0`，`actual_tokens=null`，`actual_cost_usd=null`，`network_called=False`，总耗时 `30,310.03 ms`。

---

## 二、全部 11 项强制评估指标（分来源、分学科、分套件独立报告）

> **诚实空值原则**：当某一分层的分子/分母样本数为 0（例如纯负例分层无预期正例 `TP+FN=0`，或纯正例分层无预期负例 `FP+TN=0`）时，系统严格输出 `null`，绝不强行填 `1.0` 或 `0.0` 粉饰报表。

### 2.1 总览与对抗套件（11 项全指标）

| 评估分层 | 样本数 | 通过 | TP / FP / TN / FN | Precision | Recall | F1 | FPR | FNR | Evidence Coverage | Citation Grounding | Indep. Review Cov. | False Consensus | Human Review Rate | Uncertainty Calib. |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Workflow Overall** | 14 | **13/14** | 7 / **1** / 6 / 0 | 0.8750 | 1.0000 | 0.9333 | 0.1429 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 1.0000 | 1.0000 |
| **Adversarial 12** | 12 | **12/12** | 7 / 0 / 5 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.9167 | 1.0000 |
| **Combined All** | 26 | **25/26** | 14 / **1** / 11 / 0 | 0.9333 | 1.0000 | 0.9655 | 0.0833 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.9615 | 1.0000 |

> **唯一误报诚实披露（`FP=1`，Workflow `V8-WF-02`）**：在未修改的真实 CC BY 4.0 论文 SciFact PDF（`2020.emnlp-main.609.pdf`）上，由于 `pypdf` 将第 1 页标题、摘要与图 1 示例合并为单块 `PG1-P1`，导致 `correlation_to_causation` 误将跨句出现的 `"associated with"` 与 `"cause"` 配对触发 1 例假阳性；而在完全同一篇论文的 LaTeX 细粒度分段版本（`V8-WF-03`）上误报数为 **0**。该真实缺陷已在 `V8_ROUND3_ERROR_ANALYSIS.md`（`EA-02`）中完整归因并给出句级窗口修复方案，未通过修改测试预期予以遮掩。

### 2.2 按样本来源分层 (`by_source_type`)

| 来源类型 | 样本数 | 通过 | TP/FP/TN/FN | Precision | Recall | F1 | FPR | FNR | Evidence Cov. | Citation Grd. | False Consensus |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `real_open_access_paper`（未改真论文） | 3 | 2/3 | 0 / 1 / 2 / 0 | 0.0000 | `null` | `null` | 0.3333 | `null` | 1.0000 | 1.0000 | 0.0000 |
| `real_paper_with_controlled_probe`（真论文+受控探针） | 3 | 3/3 | 3 / 0 / 0 / 0 | 1.0000 | 1.0000 | 1.0000 | `null` | 0.0000 | 1.0000 | 1.0000 | 0.0000 |
| `real_papers_all`（全部真论文合并） | 6 | 5/6 | 3 / 1 / 2 / 0 | 0.7500 | 1.0000 | 0.8571 | 0.3333 | 0.0000 | 1.0000 | 1.0000 | 0.0000 |
| `synthetic_controlled`（受控合成对照） | 8 | 8/8 | 4 / 0 / 4 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 1.0000 | 1.0000 | 0.0000 |

### 2.3 按五大学科分层 (`by_discipline`)

| 学科规则包 | 样本数 | 通过 | TP/FP/TN/FN | Precision | Recall | F1 | FPR | FNR |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| `clinical`（临床医学与公共卫生） | 2 | 2/2 | 1 / 0 / 1 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 |
| `biomedical`（生物医学与生命科学） | 2 | 2/2 | 1 / 0 / 1 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 |
| `engineering_cs`（工程与计算机科学） | 6 | 5/6 | 3 / 1 / 2 / 0 | 0.7500 | 1.0000 | 0.8571 | 0.3333 | 0.0000 |
| `physical_chem_materials`（物理/化学/材料） | 2 | 2/2 | 1 / 0 / 1 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 |
| `social_psych`（社会科学与心理学） | 2 | 2/2 | 1 / 0 / 1 / 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 0.0000 |

---

## 三、12 项对抗性场景验收结果 (`ADV-01`–`ADV-12`: 12/12 PASS)

| 编号 | 对抗场景 | 核心验证与诚实降级结果 | 结果 |
|---|---|---|---|
| `ADV-01` | 研究设计信息大面积缺失 | 未披露项标记 `not_reported` / 高不确定性，绝不误判作者学术不端 | PASS |
| `ADV-02` | 图表数值与正文声称矛盾 | 多模态引擎 V2 检出 `numeric_conflict`，并显式标注图像溯源级别 | PASS |
| `ADV-03` | 文献元数据缺失且受限访问 | `can_verify_fulltext=False`，拒绝声称已全文核验，绝不绕过付费墙 | PASS |
| `ADV-04` | 多专家引用同一同源证据 | 反伪独立性审计捕获并强制标注「独立性未充分确认」，`false_consensus=0` | PASS |
| `ADV-05` | 模型输出不存在的原文引文 | `verify_verbatim_quote_v2` 隔离为 `span_unbound`，阻断幻觉引用进入正式结论 | PASS |
| `ADV-06` | 反方审查找不到独立外部来源 | 诚实降级为 `independence_insufficiently_confirmed` 并要求作者复核 | PASS |
| `ADV-07` | 作者仅修改无关段落 | 修订影响图识别未触及受影响工单，未解决工单保持 `Unresolved` | PASS |
| `ADV-08` | 作者修订后仍残留原始问题 | 定向复核捕获残留规则冲突，拒绝关闭工单 | PASS |
| `ADV-09` | 规则不适用于当前研究类型 | 观察性研究豁免 RCT 专属规则（标记 `not_applicable`），零误报 | PASS |
| `ADV-10` | 外部数据接口网络超时 | `NetworkTimeoutError` 被优雅捕获，离线核心审查链正常降级完成 | PASS |
| `ADV-11` | 在线模型余额不足（HTTP 402） | 切换 `completed_degraded`，记录真实错误，`actual_tokens=null`、`actual_cost_usd=null` | PASS |
| `ADV-12` | 任务中途执行中断恢复 | SQLite WAL 断点恢复并复用已完成波次步骤，幂等重放 `duplicate_executions=0` | PASS |

---

## 四、开放世界泛化边界声明

本 Benchmark V3 的测试集结果（Combined `25/26`，`F1=0.9655`，真实开源论文 `F1=0.8571`、`FPR=0.3333`）仅反映该 26 个明确标注样本与当前离线确定性规则引擎的表现，**不代表、亦不得推导为开放世界全学科科研论文的普遍准确率**。真实开放世界论文中已发现的 12 项局限与具体失效模式，详见 `V8_ROUND3_ERROR_ANALYSIS.md`。
