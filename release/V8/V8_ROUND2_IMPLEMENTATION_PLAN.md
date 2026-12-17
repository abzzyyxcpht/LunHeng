# 《论衡 LunHeng》V8.0 Round 2 实施计划（V8_ROUND2_IMPLEMENTATION_PLAN）

## 一、端到端主链路架构

Round 2 将 D、E、F 三个方向与 Round 1（A、B、C）贯通为单一可验证闭环：

```
导入论文 / 载入项目稿件
  → 解析正文段落、研究设计与主张
  → 方向 D：五大学科版本化规则引擎 + 研究设计/统计/结论边界/10 维质量分析
  → 方向 E：DynamicExpertRouter 按风险与预算路由 7 类专家
            → 阶段 1 原始分析 → 阶段 2 独立反方审查（IndependentCounterReviewEngine）
            → 阶段 3 证据交叉核验 → 阶段 4 冲突解释 → 阶段 5 非多数投票裁决（含独立性未充分确认校验）
  → 方向 F（工单 V2）：自动生成受严格 11 态状态机保护的科研问题工单（模型永不自动关闭）
  → 方向 F（阅读器 V3）：双栏同步阅读器段落定位、高亮、选区建单、Diff 对比、修订影响图
  → 作者修订并提交 → Scientific Revision Impact Graph 识别最小必要复核集合
  → 定向复核（仅重跑受影响检查与专家）→ 更新跨论文证据网络 V2 与项目隔离 Research Decision Memory
  → 完整 SHA-256 审计记录 + 投稿就绪智能清单 + 可导出科研质量与复核报告
```

---

## 二、分阶段推进顺序

1. **Phase 0（当前完成）**：基线核查、创建 `feature/v8-round2` 分支、产出 `V8_ROUND2_BASELINE.md`、`V8_ROUND2_IMPLEMENTATION_PLAN.md`、`V8_ROUND2_FILE_OWNERSHIP.md`。
2. **Phase 1–2 & 4 后端并行研发（3 个独立子代理，严格文件所有权隔离）**：
   - **子代理 1（方向 D）**：五大学科规则包 `quality_rules/` + `scientific_quality_v2.py` + 独立 20 例 Quality Benchmark + 单元测试。
   - **子代理 2（方向 E）**：7 类专家 + `DynamicExpertRouter` + `IndependentCounterReviewEngine` + `ConflictAdjudicator` + 真实轨迹/预算账本 `expert_collaboration_v2.py` + 独立 16 例 Agent Collaboration Benchmark + 单元测试。
   - **子代理 3（方向 F 后端 + 第十章四大创新）**：11 态严格状态机 `ticket_workflow_v2.py` + `research_innovations_v2.py`（Decision Memory / Revision Impact Graph / Submission Readiness Intelligence / Explainable Research Decisions）+ 单元测试。
3. **Phase 3 & 5 全栈集成（主控 Agent 统一审核并接入）**：
   - 扩展 `v8_api_bridge.py`、`server.py`、`cli.py`，统一全部质量、专家、工单、创新与全链路闭环 API / CLI。
   - 构建现代化无闪烁前端 `web/v8_workspace_v3.{js,css}`（阅读器 V3 双栏同步、工单 V2 中心、专家协作可视化、科研质量驾驶舱、全局命令面板/搜索/快捷键/自动保存与草稿恢复）。
   - 接入 `web/index.html`、`web/app.js`、`web/navigator.js`，确保与 V7 / V8 Round 1 共存零倒退。
4. **Phase 6 全面验证与封版交付**：
   - 全量单元测试 + Round 2 全栈集成测试 + 独立 Quality / Agent Benchmark + V8 Round 1 回归 + V7/V6/CLI/MCP/Security 回归 + 性能压测。
   - Playwright 5 视口（`1440 / 1280 / 1024 / 768 / 390`）真实浏览器 E2E 测试 + 按钮无闪烁 DOM 稳定性实测 + 人工逐张核验关键截图。
   - 生成全部 9 份 Round 2 交付文档与可重复 13 步端到端演示脚本。
   - 清理缓存与临时文件，提交至 `feature/v8-round2`，并复验 V7.0.0 360/360 SHA-256 绝对未变。
