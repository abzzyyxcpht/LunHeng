# ScientificReproducibilityExpert v2.0.0（openJiuwen 科研统计与可复现性审查专家 · LunHeng V7）

面向实证科研论文预审、机器学习基准评测复核、医疗临床队列检验与统计报告审计的 **零 UI 依赖、跨领域可复用专家资产（Expert）**。

## 核心能力
1. **精确有理数混淆矩阵复算（`recompute_confusion_metrics`）**：全部基于 Python `fractions.Fraction` 精确计算 `accuracy`、`precision`、`recall`、`f1` 与 `specificity`，拒绝浮点误差与模型口算，按声明或推断精度的半末位（half-ULP）舍入区间诚实判定报告值兼容或冲突。
2. **数据划分守恒与泄漏核查（`verify_split_conservation`）**：校验 `train / val / test` 等划分之和与论文声明总样本量是否守恒，精准区分缺失样本（`missing_samples`）、超额/重复计数（`excess_or_overlap`）与显式跨划分重叠（`explicit_overlap`）。
3. **子集限定词口径消歧护栏（`detect_subset_qualifiers`）**：检测中英文文本中成对出现的子集限定词（如 `large test (3,733)` vs `small test (1,062)`、`dev` vs `test`、`train` vs `validation`、`full` vs `subset`），附带原文字符区间与邻近计数映射，有效预防 CASIMIR 风格的样本量误报冲突。
4. **V7 8 维度可复现缺口与 4 级统计核验边界（`audit_reproducibility_8_facets` / `classify_statistical_boundary`）**：系统排查数据集来源、划分防泄漏、指标口径、超参种子、统计检验、软硬件环境、代码可用性与伦理局限 8 项要素，并严格将统计主张划入 `directly_recomputable` / `requires_raw_data` / `consistency_check_only` / `requires_biostatistician_review` 四级诚实边界。
5. **标准 openJiuwen Expert 契约与一键工具挂载**：通过 `get_expert_profile()` 提供开箱即用的专家人格、系统提示词、评分细则与认知红线；调用 `build_openjiuwen_expert_tools()` 一键导出 4 个原生 `openjiuwen.core.foundation.tool.LocalFunction` 工具直接注册到任意 `ReActAgent` / `ReActAgentEvolve`。
6. **100% 离线零密钥运行**：纯 Python 标准库核心计算，零外部联网，保障未发表科研手稿与实验数据不出本地。
