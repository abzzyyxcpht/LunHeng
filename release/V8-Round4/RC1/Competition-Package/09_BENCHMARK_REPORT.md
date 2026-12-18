# 09｜《论衡 LunHeng》Benchmark V4 评测与独立反作弊审计报告

- **评测模式**：100% 离线确定性评估（`llm_called=false`，`network_called=false`，`actual_tokens=null`，`actual_cost_usd=null`）
- **机读回执**：[`../../validation/v8-round4-benchmark-v4-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/validation/v8-round4-benchmark-v4-receipt.json) 与 [`../../Final-Certification/v8-round4-1-benchmark-audit-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/Final-Certification/v8-round4-1-benchmark-audit-receipt.json)

---

## 1. Benchmark V4（48 例）组成与修复前后定量对比

完整保留 Round 3 的 4 份冻结原始文件（SHA-256 逐字节未篡改，历史 12 项缺陷记录原样留档），在此基础上通过通用算法工程修复全部 `EA-01` ~ `EA-12`（5 项 P0 + 7 项 P1），形成 48 例全流程评测集：

| 分层 / 子集 | 样本数 | Round 3 冻结基线（修复前） | Benchmark V4（修复后） | 关键变化 |
|---|---:|---|---|---|
| **V3 真实工作流重放**（覆盖 5 学科 14 阶段） | `14` | `13/14` PASS；Precision `0.8750`；**FPR `0.1429`**；F1 `0.9333` | **`14/14` PASS**；Precision `1.0`；**FPR `0.0`**；F1 `1.0` | 根治未改动真实 SciFact PDF 误报（`EA-02`） |
| **V3 12 项对抗与降级场景** | `12` | `12/12` PASS；FPR `0.0`；FNR `0.0` | **`12/12` PASS**；FPR `0.0`；FNR `0.0` | 保持零退化 |
| **12 项 EA 历史弱点回归** (`EA-01` ~ `EA-12`) | `12` | `12/12` 确认存在真实弱点 | **`12/12` PASS（`0/12` 残留弱点）** | 跨学科主次评分、100x 比例归一化、CI 与 p 值二分谬误、NFKC 连字引文定位等全部落地 |
| **V4 新增五大学科高难案例** | `10` | — | **`10/10` PASS** | 涵盖数据泄漏 + 子组求和矛盾、反伪独立性 `V8-V4-09`、多图跨章节溯源 |
| **总计（48 例唯一案例）** | **`48`** | — | **`48/48` PASS** | 全部分层显式区分真实公开论文与受控合成样本 |

> 历史演进基线同样完整保留：V7 冻结 39 例、V8 Round 1 开放数据 44 例、V8 Round 2 36 例，均独立归档不混算。

---

## 2. 独立反作弊审计（证明“无硬编码、无数据泄漏、无虚算”）

1. **静态源码全检**：扫描 6 个核心引擎文件（`scientific_quality_v2.py`、`deep_quality_engine.py`、`multimodal_figure_v2.py`、`cross_paper_network_v2.py`、`expert_collaboration_v2.py`、`engine.py`），**`case_id_hardcoding_hits = {}`（0 命中）**；
2. **动态随机 UUID 稳定性**：将正例与负例的 `case_id` 替换为随机 UUID 后重跑，判定结果 100% 不变；
3. **正文内容变异翻转**：对 `REG-R3-EA05` 第 6 段注入真实缺陷文本，判定从 `False` 精准翻转为 `True`；
4. **零分母严格 `null` 审计**：不含正例或不含负例的分层（如纯正常公开论文子集 `TP+FN=0`）严格返回 `null` 而非虚假 `1.0` 或 `0.0`，**0 违规**；
5. **诚实认识论边界**：48 例离线基准仅用于验证规则精确度、引文定位与防退化，**绝不宣称开放世界任意期刊/扫描 PDF 下的 100% 准确率**。
