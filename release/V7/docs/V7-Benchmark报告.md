# 《论衡 LunHeng》Flagship V7 科研评测基准综合报告（V7-Benchmark报告）

- **评测架构**：三套离线确定性冻结基准集（核心 15 例 + 多模态图表 12 例 + 跨论文全文 12 例，共 **39 案例**） + 独立隔离的 6 态诚实在线多模型评测框架
- **真实数据来源**：
  - `release/V7/benchmark/core-v7/v7_multi_model_eval.json`（同步自 `demo/evidence/benchmark/v7_multi_model_eval.json`）
  - `release/V7/benchmark/multimodal/v7_multimodal_receipt.json`（同步自 `demo/evidence/benchmark/v7_multimodal_receipt.json`）
  - `release/V7/benchmark/cross-paper/v7_cross_paper_receipt.json`（同步自 `demo/evidence/benchmark/v7_cross_paper_receipt.json`）
- **认识论声明**：以下所有离线分数均在 **0 外部大模型调用、\$0.0000 费用** 下测定，严格反映受控冻结基准集的可复现工程表现，**不得外推为真实开放论文的通用科研准确率**；在线模型评测与离线基准完全分列，绝不混淆。

---

## 一、核心科研任务冻结集（15 案例 × 3 轮重复，4 模式横向对照）

### 1.1 四模式定量指标总表（`N = 15`，`R = 3`，0 LLM）

| 执行模式 | 通过案例 | Precision | Recall | F1 | Evidence Grounding | Citation Acc | FPR | Hallucination | Human Agree | WAL 故障恢复 | P50 / P95 延迟 (ms) |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`pure_rules_v5`**（纯规则基线） | 6 / 15 | 0.8333 | 0.3846 | 0.5263 | 0.8750 | 0.3333 | 0.5000 | 0.6667 | 0.4000 | N/A | 1.63 / 83.63 |
| **`v5_consistency_stack`**（V5 一致性栈） | 10 / 15 | 0.9000 | 0.6923 | 0.7826 | 0.9091 | 0.3333 | 0.5000 | 0.6667 | 0.6667 | N/A | 3.95 / 195.10 |
| **`v6_evidence_intel`**（V6 证据智能栈） | **15 / 15** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** | **1.0000** | N/A | 4.20 / 186.80 |
| **`v7_agent_planner`**（V7 16 工具动态重规划 Agent） | **15 / 15** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** | **1.0000** | **1.0000 (5/5)** | 104.73 / 512.06 |

### 1.2 从 V6（12/15）到 V7（15/15）的泛化修复审计

- **V6 遗留缺口**：V6 `v6_agent_planner` 在 `BENCH-10`（无证主张）、`BENCH-12`（跨版本失效）、`BENCH-13`（审稿回复错配）上因工具能力注册不完整与修订上下文未透传导致 3 项漏检（12/15，F1 = `0.8696`）。
- **V7 根因修复**：
  1. 在 `tool_registry.py` 与 `v7_planner_tools.py` 中增量注册 4 项通用工具：`claim_strength_audit`、`rebuttal_verification`、`multimodal_figure_audit`、`cross_paper_verification`（总计 **16 项声明式工具**）；
  2. 升级 `agent_orchestrator_v6.py` 动态重规划逻辑，依据稿件特征与修订上下文通用触发子流；
  3. **零硬编码审计与泛化验证**：源码扫描确认 0 处针对 `BENCH-10/12/13` 案例 ID 的条件分支；专项测试 `test_v7_planner_and_model_eval.py`（9/9 PASS）在全新未见跨学科稿件上验证 `claim_strength_audit`、`rebuttal_verification`、动态重规划与 HITL 审批阻断（模型严禁自动关闭工单）。

---

## 二、V7 多模态科研图表冻结基准（12 案例）

- **数据集版本**：`lunheng.multimodal-bench.v7.0`（含矢量折线/柱状图、光栅双系列图、双子图 `(a)/(b)`、误差棒重叠检验、图表与正文/表格数值冲突、QASPER 实稿嵌入图、低清模糊图、显微图与恶意 SVG 安全用例）
- **实测总览**（`llm_called = false`，`network_called = false`，完整运行时 `PIL + numpy + pypdf`）：
  - **总通过率**：**12 / 12 (100.0%)**
  - **图表结构识别准确率**：`1.0000`（12/12）
  - **平均数值提取误差**：**`0.193%`**（7 个定量坐标校验点；显式归类为 `image_estimated`，不冒充原始实验数据）
  - **多子图定位准确率**：`1.0000`（5/5）
  - **图表-正文/表格一致性判定准确率**：`1.0000`（8/8，混淆矩阵 `TP=5, FP=0, TN=6, FN=0`，`FPR=0.0000`, `FNR=0.0000`）
  - **人工复核诚实触发率**：**`50.0%`**（6/12 案例为刻意设计的低清/显微/复杂图或冲突边界，系统拒绝猜测并如实提示人工复核）

---

## 三、V7 跨论文全文证据冻结基准（12 案例）

- **数据集版本**：`lunheng.cross-paper-bench.v7.0`（含 QASPER/CASIMIR CC BY 4.0 真实开放全文、部分支持、特定研究条件扩大泛化、数值矛盾、多篇文献正反分歧、同团队同数据集非独立去重、仅摘要/仅元数据/付费墙不可核验、Prompt Injection 隔离等）
- **实测总览**（总耗时 `1,282.69 ms`，平均 `35.64 ms/例`，外部网络调用 `0` 次）：
  - **总通过率**：**12 / 12 (100.0%)**
  - **问题引文检测**：`Precision = 1.0000`，`Recall = 1.0000`，**`F1 = 1.0000`**（混淆矩阵 `TP=10, FP=0, TN=6, FN=0`）
  - **5 级引文支持判定准确率**：`1.0000`
  - **逐字原文 + SHA-256 锚定率**：`1.0000`
  - **研究条件扩大（Scope Over-Generalization）检出率**：`1.0000`
  - **同团队/同数据集非独立来源去重准确率**：`1.0000`
  - **元数据/付费墙诚实不可核验率**：`1.0000`（幻觉率 `0.0000`）
  - **安全注入隔离率**：`1.0000`

---

## 四、真实在线多模型评测与隐私门禁状态（6 态诚实分类）

系统严格定义 6 类在线执行状态，防止任何网络故障、余额耗尽或策略阻断被误记为 `completed` 或 0 分失败：

| 模型配置 Profile | 协议与端点 | 凭据来源 | 默认隐私门禁态 (`allow_external_transmission=False`) | 授权探活实测态 | 诚实说明 |
| --- | --- | --- | --- | --- | --- |
| `minimax_flash_single_low` | Anthropic (`api.minimaxi.com`) | Windows DPAPI | `skipped_by_privacy_policy` | **`blocked_insufficient_balance`** | 真实远端返回 **`HTTP 402 insufficient_balance_error`**（同密钥探活 `MiniMax-M2.5`/`M2.7` 均返回 402，已确认非协议缺陷） |
| `minimax_flash_single_medium` | Anthropic (`api.minimaxi.com`) | Windows DPAPI | `skipped_by_privacy_policy` | **`blocked_insufficient_balance`** | 同上；绝不伪造分数、Token、延迟或费用 |
| `minimax_flash_workswarm_multi` | Anthropic (`api.minimaxi.com`) | Windows DPAPI | `skipped_by_privacy_policy` | **`blocked_insufficient_balance`** | 同上；`multi_agent_gain` 如实标 `not_both_executed` |
| `deepseek_chat` | OpenAI (`api.deepseek.com/v1`) | `DEEPSEEK_API_KEY` | `skipped_by_privacy_policy` | `unconfigured_needs_api_key` | 未配置密钥（历史实机 DeepSeek 调查另独立存于 `live_deepseek_e2e.json`） |
| `qwen_plus` | OpenAI (`dashscope.aliyuncs.com`) | `DASHSCOPE_API_KEY` | `skipped_by_privacy_policy` | `unconfigured_needs_api_key` | 未配置密钥 |
| `claude_sonnet` | Anthropic (`api.anthropic.com`) | `ANTHROPIC_API_KEY` | `skipped_by_privacy_policy` | `unconfigured_needs_api_key` | 未配置密钥 |
| `modelarts_deepseek` | OpenAI (Huawei ModelArts) | `MODELARTS_API_KEY` | `skipped_by_privacy_policy` | `unconfigured_needs_api_key` | 未配置密钥 |

---

## 五、一键复现命令

```powershell
cd demo
.\.venv\Scripts\python.exe -B -X utf8 tools\generate_v7_benchmark_receipts.py
.\.venv\Scripts\python.exe -B -X utf8 -m unittest prototype.tests.test_v7_planner_and_model_eval prototype.tests.test_v7_multimodal_figure_engine prototype.tests.test_v7_cross_paper_evidence -v
```
