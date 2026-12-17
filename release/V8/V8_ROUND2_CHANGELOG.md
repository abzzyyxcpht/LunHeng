# 《论衡 LunHeng》V8.0 Next Generation — Round 2 变更日志 (CHANGELOG)

## [8.0.0-round2] — 2026-12-17（分支：`feature/v8-round2`）

### 新增核心能力 (Added)
- **方向 D — Deep Scientific Quality Engine V2**:
  - 新增可扩展版本化学科规则框架 `demo/prototype/quality_rules/` 及 5 大学科内置规则包（生物医学 8 条、临床医学 8 条、工程与计算机 8 条、物理化学材料 7 条、社会科学与心理学 7 条，合计 38 条规则，0 冲突，83 项内置自测全过）。
  - 新增 SQLite WAL 规则治理库 `QualityRuleStore`，支持规则启停、版本追踪、冲突诊断与候选规则隔离区（模型提案严禁自动生效，必须回归测试通过且经作者批准）。
  - 新增 `demo/prototype/scientific_quality_v2.py`：11 项研究设计审查（按研究类型公平豁免）、12 项统计审查（严格区分 A 确定性数学 / B 上下文方法疑点 / C 专业人工判断）、6 级主张强度分类、10 维独立质量评估（不折叠为单一总分）、增量定向复核与 Markdown 报告生成。
  - 新增独立 20 例质量基准 `v8_quality_v2_cases.json`（5 大学科 × 4 例，20/20 PASS，0 硬编码）。
- **方向 E — Dynamic Expert Collaboration V2**:
  - 新增 `demo/prototype/expert_collaboration_v2.py`：7 类正式科研专家契约、Kahn 算法无环动态路由、WAL 断点暂停/恢复与幂等控制、5 阶段独立反证引擎、强制反伪独立性审计（同源/同模型统一标记 `独立性未充分确认`）、13 字段逐字证据校验器、非多数投票冲突裁决器与诚实预算/模型状态遥测。
  - 新增独立 16 例专家协作基准 `v8_expert_collab_cases.json`（16/16 PASS，8 项指标全 1.0，离线 `actual_tokens=null` / `actual_cost_usd=null`）。
- **方向 F & 第 10 节创新模块**:
  - 新增 `demo/prototype/ticket_workflow_v2.py`：严格 11 态工单状态机、模型永不可关闭与仅口头回复不可关闭硬门禁、安全可逆撤销、去重/聚类/依赖图、SQLite 触发器保护 SHA-256 审计链。
  - 新增 `demo/prototype/research_innovations_v2.py`：项目级严格隔离研究决策记忆（禁止外部训练与跨项目共享）、7 类传播目标科学修订影响图与最小必要复核计划、投稿就绪智能（`predicts_acceptance=False`）、七要素可解释研究决策卡。
  - 新增现代前端工作台 `demo/prototype/web/v8_workspace_v3.js` 与 `v8_workspace_v3.css`：双栏同步阅读器 V3、工单 V2 中心、动态专家工作区、质量驾驶舱、本地自动保存与草稿恢复、统一通知中心、安全快捷键与持久壳零闪烁架构。
- **全栈 API / CLI / 测试与验收脚本**:
  - `v8_api_bridge.py` & `server.py` 新增 7 个 GET 与 16 个 POST Round 2 路由（严格 HTTP 403/404/400 错误映射）。
  - `cli.py` 新增 7 个 Round 2 子命令并扩展 `v8-benchmark --suite round2|all_v8`。
  - 新增 4 套自动化测试（47/47 PASS）、13 步可复现演示脚本（13/13 PASS）与 Playwright 5 视口真实浏览器 E2E 脚本（22/22 PASS）。

### 修复与优化 (Fixed)
- 修复 `v8_research_engine.js` 全量替换 `root.innerHTML` 导致的点击闪烁问题，统一迁移至持久外层壳 + 局部插槽更新模式。
- 修复 `v8_workspace_v3.css` 在 390px 移动端视口下标签栏折行与下拉框溢出的布局细节，实测 5 视口均 0px 水平溢出。
- 保持 V7.0.0 正式基线（`v7.0.0` Tag、`76a39cdc`、`release/V7/`、39 例冻结基准、竞赛交付 ZIP）与 V8 Round 1 基准（44 例）100% 未变更且向后兼容。
