# 《论衡 LunHeng》V8.0 Round 3 — 决赛现场 12 幕真实公开论文演示脚本

- **演示论文**：Dasigi et al. (NAACL 2021), *A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers (QASPER)*
- **合法授权与溯源**：ACL Anthology `2021.naacl-main.365` · DOI `10.18653/v1/2021.naacl-main.365` · **CC BY 4.0** · 12 页 / `50,144` 字符 · 原始 PDF SHA-256 `b15b4378988ed4e553dd312eaf334411abcf1fb28c53b846d360435eb55cd193`（原件未改 `original_pdf_unmodified=true`）
- **后端实测回执**：`release/V8-Round3/validation/v8-round3-12act-demo-receipt.json`（**4/4 模式 × 12 幕 = 48/48 幕 100% PASS**，WAL 演示账本 SHA-256 链 `valid=true`）
- **一键运行方式**：
  - Web UI：「V8 工作台 V3」→「Agent 轨迹与 12 幕演示」→ 选择容灾模式 → 点击 **「运行 12 幕 QASPER 真实论文演示」**
  - CLI：`python -m prototype.cli v8-demo-12act --mode normal_offline_deterministic`
  - 批跑脚本：`python tools/run_v8_round3_12act_demo.py`

---

## 一、标准 12 幕现场演示脚本（总时长约 3–5 分钟，全链路实测耗时 10.58 秒）

| 幕次 | 演示环节 | 评委现场所见真实引擎行为与可核验输出 | 实测耗时 (ms) |
|---:|---|---|---:|
| **第 1 幕** | **真实开源论文受理与哈希核验** | 载入 QASPER CC BY 4.0 论文（12 页 / 50,144 字符），实时校验原始 PDF SHA-256 一致性，确认 0 外网请求 | 5.91 |
| **第 2 幕** | **全文长文档解析与学科识别** | 解析全部 12 页正文，自动识别学科 `engineering_cs` 与研究类型 `ml_benchmark` | 377.03 |
| **第 3 幕** | **深度科研质量引擎 V2 扫描** | 10 维独立质量评估完成，触发 8 条 `ECS-*` 规则缺口（基线公平性、数据防泄漏、消融、污染排查、复现包等）与 10 条主张评估，0 LLM / 0 自动改写 | 905.42 |
| **第 4 幕** | **展开 10 要素可解释科学判断面板** | 展示规则 `ECS-BASE-003` 的 10/10 要素面板，逐字校验命中 3 条原文；显式声明 `hidden_chain_of_thought_fabricated=false`、`auditable_evidence_only=true` | 0.57 |
| **第 5 幕** | **动态专家路由与 Kahn DAG 并行执行** | 从 7 类专家中按需激活 5 位（2 个并行波次，`cycle_free=true`），其余 2 位显式标注 `not_executed` 与跳过原因 | ~1800 |
| **第 6 幕** | **五阶段盲态独立反证与防伪独立性审计** | 完成 5/5 阶段反方审查；反伪独立性审计如实标注「独立性未充分确认」（离线同源不冒充多源独立） | ~450 |
| **第 7 幕** | **非多数投票冲突裁决（保留未决分歧）** | `majority_vote_used=false`，完整保留专家分歧清单供作者核查 | ~50 |
| **第 8 幕** | **生成工单 V2 并现场演示两大硬门禁** | （a）模型越权关闭工单 → **HTTP 403** 拦截；（b）作者仅提交口头回复未改正文 → 工单保持 `Unresolved`（Resolved=0） | ~120 |
| **第 9 幕** | **作者提交受控实质修订与科学修订影响图** | 在内存中对目标段落追加方法与复现细节修订说明（不改写原 PDF），计算最小必要定向复核计划 | ~15 |
| **第 10 幕** | **定向增量复核与工单闭环** | 仅重跑受影响规则（未触及规则跳过率 **37.5%** 且证据 100% 等价），通过定向复核后由作者显式确认关闭目标工单 | ~1600 |
| **第 11 幕** | **证据网络 V2、项目决策记忆、就绪评估与效率审计** | 更新跨论文证据网络、写入本项目严格隔离决策记忆、输出投稿就绪清单（`predicts_acceptance=false`），实测只读哈希缓存加速 **803.78x**（`860.05 ms → 1.07 ms`） | ~4800 |
| **第 12 幕** | **导出可审计 Markdown 报告与双 SHA-256 账本** | 导出完整 Markdown 报告并计算报告 SHA-256；校验工单审计链与 `v8_demo_runs.sqlite3` WAL 演示账本均 `valid=true` | ~180 |

---

## 二、现场 4 种容灾演练模式（评委可任意点选验证）

1. **`normal_offline_deterministic`**（`12/12 PASS`，`10,585 ms`）：全离线确定性闭环，21 项真实工具调用，`actual_model_status=not_called_offline`，`actual_tokens=null`，`actual_cost_usd=null`。
2. **`network_degraded`**（`12/12 PASS`）：注入外部网络不可达/超时场景，安全捕获异常并自动降级至离线核心质量与专家审查链，核心闭环零中断。
3. **`model_unavailable_402`**（`12/12 PASS`）：模拟真实线上模型余额不足（HTTP 402），系统状态切为 `completed_degraded`，记录真实错误详情，绝不伪造 `model_succeeded=true`、Token 或费用。
4. **`fault_recovery_wal`**（`12/12 PASS`）：在多专家第 1 波次后人为触发任务中断暂停，随后从 SQLite WAL 恢复续跑——**复用第 1 波次全部 4 个已完成步骤，重复执行数 = 0**，最终 12 幕全部闭环通过。
