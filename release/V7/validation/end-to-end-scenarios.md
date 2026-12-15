# Flagship V7 三大真实科研闭环端到端验收报告

- **执行时间 (UTC)**：`2026-12-15T11:15:09.963137+00:00`
- **验证模式**：真实本地 HTTP 服务 + 真实 SQLite WAL + 真实 Chromium Playwright UI（0 Mock，0 外部模型伪造）
- **总判定**：**PASS (3/3)**

## SCENARIO-1 · 图表与正文一致性核查闭环（真实 QASPER 论文 + 矢量图冲突）
- **结果**：`PASS`
- **输入指纹 SHA-256**：`2397f3d37fc8b493ef3d8a9b3bad9695f101b84d318f892c05ec3dab18ac92ec`
- **现场截图**：`release/V7/validation/scenario-screenshots/scenario1_multimodal_figure.png`
- **关键实测指标**：
```json
{
  "qasper_figures_extracted": 2,
  "svg_chart_type": "bar_chart",
  "figure_claim_links": 1,
  "graph_extension_nodes": 12,
  "provenance_strictly_separated": true,
  "audit_event_id": "evt_4f1d5475b95f4b",
  "annotation_id": "ann_85d61e5da03849"
}
```

## SCENARIO-2 · 跨论文全文引文核验、条件范围匹配与同团队非独立去重闭环
- **结果**：`PASS`
- **输入指纹 SHA-256**：`5fc85741b6b449f82e1a5fb2e04af0435edd975307f9146bcc34af1b48e07048`
- **现场截图**：`release/V7/validation/scenario-screenshots/scenario2_cross_paper.png`
- **关键实测指标**：
```json
{
  "verdict_summary": {
    "directly_supported": 1,
    "partially_supported": 0,
    "contextually_supported": 1,
    "contradicted": 1,
    "unverifiable": 1
  },
  "access_tier_summary": {
    "open_fulltext": 0,
    "user_authorized_fulltext": 3,
    "abstract_only": 0,
    "metadata_only": 0,
    "restricted_access": 1
  },
  "scope_warnings": 1,
  "non_independent_clusters": 1,
  "r4_restricted_verdict": "unverifiable",
  "cross_project_zero_leak_verified": true
}
```

## SCENARIO-3 · 多智能体动态重规划、HITL 人工审批拦截与 WAL 0 重复恢复闭环
- **结果**：`PASS`
- **输入指纹 SHA-256**：`9d8789c3b8b16795948c3416166a2abe0ce424223c22e93735d5ed7dc1b2b8b2`
- **现场截图**：`release/V7/validation/scenario-screenshots/scenario3_multi_agent_hitl.png`
- **关键实测指标**：
```json
{
  "run_id": "v6run_1ace51bd3fd7",
  "initial_status_hitl_blocked": "awaiting_human",
  "replan_events": 1,
  "resumed_final_status": "completed",
  "skipped_already_completed_steps": 5,
  "trace_events": 19
}
```

## 五视口响应式布局核验
| 视口 | 横向溢出 (px) | 结论 |
|---|---:|---|
| `1920x1080` | -10 | PASS |
| `1440x900` | -10 | PASS |
| `1280x800` | -10 | PASS |
| `1024x768` | -10 | PASS |
| `390x844` | -10 | PASS |
