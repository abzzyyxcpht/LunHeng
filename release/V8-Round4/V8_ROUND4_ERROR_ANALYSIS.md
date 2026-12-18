# 《论衡 LunHeng》V8.0 Round 4 — 12 项历史弱点（EA-01 ~ EA-12）系统性修复与回归分析报告

- **历史冻结输入基线**：`demo/evidence/benchmark/v8_round3_error_analysis.json`（SHA-256 `e8c9841ae3290136162ce5b530a84038319a2f9e545c5392c4257e3a1c09d47e`，保持不可变）
- **修复验证机读回执**：`release/V8-Round4/validation/v8-round4-ea-remediation-receipt.json`
- **修复前 vs 修复后核心结论**：
  - 修复前（Round 3 主动探针）：**`12 / 12`** 确认真实算法弱点（P0 5 项、P1 7 项、P2 0 项、P3 0 项）
  - 修复后（Round 4 实时复测）：**`0 / 12`** 剩余弱点；**`12 / 12`** 新增 EA 专项回归案例 PASS；V3 Workflow 14 真实误报数由 1 降至 0（FPR `0.1429 -> 0.0000`）；历史 V7/V8 引擎测试零回归（272/272 PASS）。

---

## 1. 优先级分级总览

| 优先级 | 数量 | 已修复 | 专项回归通过 | 剩余弱点 |
|---|---:|---:|---:|---:|
| **P0（高危误判 / 统计失真 / 学科错判）** | 5 | 5 | 5/5 | 0 |
| **P1（边界漏检 / 比例单位 / 字体连字 / PDF 分段串扰）** | 7 | 7 | 7/7 | 0 |
| **P2 / P3** | 0 | 0 | — | 0 |
| **总计** | **12** | **12** | **12/12** | **0** |

---

## 2. 逐项根因、通用算法修复与前后实测对比

| ID | 优先级 | 目标引擎与文件 | Round 3 真实根因 | Round 4 通用算法修复（零案例 ID 硬编码） | 修复前 → 修复后实测 | 回归案例 ID |
|---|---|---|---|---|---|---|
| **EA-01** | P0 | `scientific_quality_v2.py` | SciFact 生物医学示例区单次出现 `systematic review` 盖过全文 ML 基准特征，误判为 `meta_analysis` 导致全部 8 条 `ECS-*` 变为 `not_applicable` 且 `uncertainty_tier` 降为 `low` | 对 Title/Abstract/Methods 线索施加 `2.5x` 权重并剔除 References；`engineering_cs` 主导时需 `>=2` 条独立综述强线索才判 `meta_analysis`；100% 规则 `not_applicable` 时强制 `uncertainty_tier="high"` | `meta_analysis (8/8 NA, low)` → `ml_benchmark (0/8 NA, high)` | `REG-R3-EA01` PASS |
| **EA-02** | P1 | `deep_quality_engine.py` | `pypdf` 将第 1 页标题/摘要/示例拼入单段 `PG1-P1`，段落级共现窗口误将远距 `associated with` 与情态语 `would cause` 判为因果越界 | 将同段 `correlation_as_causation` 收紧至同句或相邻 `<=2` 句（`<=350` 字符）窗口，并排除情态虚拟结构（`would/could/may/might/can + cause`） | `PG1-P1` 误报 → **0 误报** | `REG-R3-EA02` PASS |
| **EA-03** | P1 | `deep_quality_engine.py` | 伦理/知情同意/薪酬模板句以及条件句 `in all cases when/where` 误触发 `small_sample_overgeneralization` | 过滤伦理/同意/补偿样板文本与条件限定句，将小样本过度推广限定于实质结论陈述（仍保留显式结论词 `therefore/thus/proves/cures/universally` 检出） | 样板/条件句误报 → **0 误报**（且保留 V7 结论越界检出） | `REG-R3-EA03` PASS |
| **EA-04** | P0 | `deep_quality_engine.py`, `scientific_quality_v2.py` | 科学计数法 `10^-3` / `10^{-3}` / `2.1 × 10^-4` / `1e-4` 正则仅截断为 `p=10 > 1`，并修复 `extracted_statistics` 透传 | 完整解析 `10^-k`、`10^{-k}`、`×10^-k`、`e/E` 及 Unicode 上标科学计数法并换算实值（如 `0.001`）后再做 `[0, 1]` 区间检验 | 误报 `p=10 > 1` → 准确解析 `0.001`（**0 误报**） | `REG-R3-EA04` PASS |
| **EA-05** | P0 | `deep_quality_engine.py` | 因果断言匹配未检视前置 45 字符 / `<=6` 词窗口内的中英文否定词（`cannot`、`do not`、`并不`、`无法`等），将作者诚实非因果声明误报为过度断言 | 引入前置 45 字符 / 6 词中英文否定作用域守卫 | 非因果声明误报 → **0 误报** | `REG-R3-EA05` PASS |
| **EA-06** | P0 | `scientific_quality_v2.py` | 通用词 `baseline` 被独占计入 `engineering_cs`，导致临床队列研究错判为计算机学科 | 要求 `baseline` 须与 ML 特征共现才计入 `engineering_cs`，并扩充临床流行病学特征词（`cohort`、`odds ratio`、`hazard ratio`、`dementia` 等） | 临床队列错判 `engineering_cs` → 准确判为 `clinical / observational` | `REG-R3-EA06` PASS |
| **EA-07** | P1 | `scientific_quality_v2.py` | 过度依赖显式因果动词与 `N<30` 硬阈值，漏检观察性/单中心小样本研究中的临床处方祈使语（`should prescribe`、`recommend routine administration`、全球外推） | 扩展观察性/小样本单中心研究对临床处方祈使语与全球外推的检测规则，标记为 `Potentially Overstated` | 漏检（FN） → **准确检出（TP）** | `REG-R3-EA07` PASS |
| **EA-08** | P1 | `deep_quality_engine.py`, `scientific_quality_v2.py` | `95% CI` 正则未允许 `%`/`％` 后缀导致倒置区间 `88.2% - 81.5%` 漏检；未解析括号内分组求和（`58 males and 52 females != 100`） | 允许 CI 端点可选 `%`/`％` 后缀；解析括号内分组人数加和并与总样本校验 | 漏检（FN） → **两项确定性冲突均准确检出（TP）** | `REG-R3-EA08` PASS |
| **EA-09** | P0 | `deep_quality_engine.py` | `ci_point_estimate_ordering` 跨指标误将 CI 之后的 `Cohen's d` 与原始量纲 `95% CI [28.4, 56.6]` 强行配对 | 将 `95% CI` 严格绑定至紧邻前置点估计（`<=25` 字符），禁止跨指标与后置效应量错配（同时保留真实越界点估计检出） | 跨指标误报 → **0 误报** | `REG-R3-EA09` PASS |
| **EA-10** | P1 | `multimodal_figure_v2.py` | 无量纲 `[0, 1]` 图表数值（`0.8462`）与正文百分比（`85%`）未检验 `100x` 等价换算；未继承未旋转左侧 SVG 纵轴单位（`Latency (ms)`） | 增加 `[0, 1]` 比例轴与正文 `%` 的 `100x` 等价归一化，并继承未旋转左侧 SVG 纵轴单位 | 误报冲突 → **0 误报且成功继承 `ms` 单位** | `REG-R3-EA10` PASS |
| **EA-11** | P1 | `cross_paper_network_v2.py` | 仅凭统计显著性二分词法极性将同方向、置信区间重叠的效应估计误判为 `true_evidence_conflict`（p-value dichotomania） | 增加反 p 值二分谬误判定：OR/HR/RR/MD/SMD 效应方向一致且 95% CI 重叠时归为 `indeterminate`（`precision_difference_detected=True`） | 误报 `true_evidence_conflict` → **`indeterminate`（精度差异）** | `REG-R3-EA11` PASS |
| **EA-12** | P1 | `expert_collaboration_v2.py` | `verify_verbatim_quote_v2` 严格字符比对导致 PDF 连字（`ﬁ`/`ﬂ`/`ﬀ`）被误拒为 `span_unbound` | 在逐字校验中引入 Unicode NFKC 归一化并精确回映原文字符坐标（如 `[182, 225]`），同时保持对真实篡改/捏造引文的 0 容忍拦截 | 误拒 `span_unbound` → **`verified_verbatim`（`span [182, 225]`）** | `REG-R3-EA12` PASS |

---

## 3. 诚实边界说明

上述 12 项均采用通用算法修复（`test_v8_round4_ea_fixes_and_benchmark_v4.py` 包含静态正则反硬编码审查与动态内容变异翻转验证）。离线确定性引擎依然不替代人类同行评审或原始数据复算。
