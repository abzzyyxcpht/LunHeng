---
name: evidence-gated-review-swarm
version: 2.0.0
description: 通用型 openJiuwen WorkSwarm 蜂群技能模板（SwarmSkill v2.0.0 / LunHeng V7 兼容）：封装「确定性规则基线 (map_parallel) + 多角色并行盲审 (parallel + agent) + 逐字证据闸门 (拦截 span_unbound) + 一票否决交叉质询 (verify) + WAL 人工审批暂停/恢复 (human) + BudgetLedger 令牌熔断」完整编排闭环。零 UI 依赖，可跨科研审稿、法务合同审查、财报审计、代码安全评审复用。
---

# Evidence-Gated Review Swarm v2.0.0 — openJiuwen 可复用蜂群技能（SwarmSkill）

## 为什么是通用 SwarmSkill

高风险文档审查（学术论文、法务合同、财报底稿、安全代码审计）都有相同的多智能体编排痛点：
- 纯规则引擎覆盖不到语义风险，纯多 Agent 讨论又容易“群聊幻觉”或用多数决抹平少数关键反证；
- 人类复核往往耗时长，需要持久化断点（WAL）暂停等待人类签字，恢复时不能重复花钱重跑前面的 LLM 专家调用。

本 SwarmSkill 直接基于 `openjiuwen.agent_teams.workflow.engine.swarmflow` 原语封装了一套**领域无关的五阶段双轨编排模板**（`swarmflow_template.py`）：

1. **`map_parallel` 确定性基线轨**：并行跑零幻觉正则/规则扫描；
2. **`parallel` + `agent(schema=...)` 并行盲审轨**：多专家角色相互隔离并行独立评审，结构化 JSON 输出；
3. **逐字证据闸门（Verbatim Gate）**：非原文逐字子串的候选意见直接隔离为 `span_unbound`，绝不进入交叉质询；
4. **`verify(Reviewer(kind='verdict'))` 一票否决交叉质询**：调用 WorkSwarm 原生 `verify()` 原语——只要任一复核专家投出 `fail`，即保留完整正反双方意见进入 `disputed_findings`，绝不多数决吞没异议；
5. **`human()` WAL 暂停与恢复 + `BudgetLedger` 预算熔断**：暂停后在磁盘落盘 `journal.json` 与 `journal.json.wal`，人工回复后恢复执行时原生从 journal 重放已完成的盲审与质询结果（**零重复模型调用**）。

## 跨领域自检（以法务云服务 MSA 合同审查为例）

无需修改任何业务代码，直接在 WorkSwarm 环境运行自带的法务合同跨领域自检脚本：

```bash
python scripts/verify_swarmskill.py --output verification.json
```

自检将真实调用 `openjiuwen.agent_teams.workflow.engine.runner.run_workflow` 完成：
- 2 条确定性条款扫描（`map_parallel`）；
- 3 位法务/商务/合规角色并行盲审（`parallel + agent`）；
- 逐字闸门真实放行 2 条真实条款风险、拦截 1 条故意注入的 `span_unbound` 幻觉条款；
- `verify()` 一票否决保留 1 条分歧论点；
- `human()` WAL 暂停后恢复，并断言恢复阶段 **0 次额外 LLM 调用**（journal 重放命中）！

## V7 兼容说明（v2.0.0）

- 保持纯粹的领域无关 5 阶段 SwarmFlow 编排单一职责；与 LunHeng V7 多模态/跨文献工作流协同运行时，所有外部文献摘录与 OCR 视觉读数须先经不可信隔离与溯源标注后再作为只读证据送入盲审，且一票否决结果永不覆盖确定性轨道 A 基线。

公开仓库：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
