# 《论衡 LunHeng》V8.0 Next Generation — Round 2 可复现 13 步端到端演示脚本说明

本演示完整复现第 11.4 节规定的科研质量与专家协作全闭环场景，提供 **命令行一键自动演示** 与 **浏览器现场演示** 两种路径。

---

## 1. 一键自动化复现命令（推荐评委快速核验）

```powershell
Set-Location 'e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\v8-worktree\demo'
& 'e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\demo\.venv\Scripts\python.exe' tools\run_v8_round2_demo.py
```

- **实测最新结果**: `V8 Round 2 13-Step Demo: 13/13 PASS (5394.92 ms)`
- **结构化回执**: `release/V8/validation/v8-round2-demo-receipt.json`（含全部 13 步输入输出统计、0 次模型调用、0 次外网请求）。

---

## 2. 13 步演示逐项说明与实测产出

| 步骤 | 演示内容 | 实测关键指标（`v8-round2-demo-receipt.json`） |
|---:|---|---|
| 1 | 导入临床多中心观察性研究示例稿件（CardioShield）并解析段落结构 | 4 个结构化段落（Abstract / Methods / Results / Discussion） |
| 2 | 自动识别学科、研究类型与科研主张 | `clinical / observational`，提取 3 条科研主张 |
| 3 | 执行深度科研质量引擎 V2（10 维 + 11 项研究设计 + A/B/C 统计） | 输出 10 维独立评估（不折叠为单一总分） |
| 4 | 动态专家路由与 5 阶段独立反证审查 | 选中 5 位专家，2 位显式 `not_executed`；独立性=`独立性未充分确认`；`majority_vote_used=false` |
| 5 | 自动去重生成工单 V2 与七要素可解释研究决策卡 | 生成 6 张带逐字证据与依赖关系的工单 + 6 张可解释决策卡 |
| 6 | 在阅读器 V3 定位问题原文段落 | 关联至工单与原文段落锚点 |
| 7 | **硬门禁演示一：仅提交口头说明而不修改正文** | `verbal_resolved_count = 0`（工单维持 `Unresolved`，绝不自动关闭） |
| 8 | 作者提交实质修订（修正样本总和、补 95% CI 与 FDR、降调因果措辞、补局限性）并计算科学修订影响图 | `changed_paragraphs = 4`, `affected_tickets = 3` |
| 9 | 触发最小必要定向质量复核（跳过未受影响规则） | `resolved_findings = 6`, 仅重评 `4` 条受影响规则 |
| 10 | 证据核验通过且作者确认后更新工单状态 | `3 / 6` 受修订覆盖工单闭环进入 `Resolved` |
| 11 | 同步更新跨论文证据网络 V2 与项目级研究决策记忆 | 证据网络 11 节点；项目决策记忆沉淀 10 条隔离记录 |
| 12 | 刷新投稿就绪智能清单 | `predicts_acceptance = false`, `acceptance_probability = null`, 剩余 2 项阻断提示 |
| 13 | 导出可追溯 Markdown 科研质量报告与 SHA-256 审计链 | Markdown 报告 `3739` 字符；SHA-256 审计链 `audit_chain_valid = true` |

---

## 3. 浏览器交互现场演示脚本（5 分钟完整演示）

1. 启动 `python -m prototype.server --port 8780` 并打开 `http://127.0.0.1:8780/` → 点击 **「V8 工作台 V3」**（自动运行真实全链路分析）。
2. **阅读器 V3**: 点击右侧任意高风险工单的「定位原文」→ 左栏精准跳转高亮；输入框搜索 `mortality` 演示实时 `<mark>` 高亮。
3. **硬门禁现场验证**: 右栏切换「修订 Diff 与影响图」→ 先点「测试：仅口头回复」展示 `Resolved=0`；再修改 `#p1` 正文观察红删绿增 Diff → 点「计算科学修订影响图」→ 点「提交实质修订并定向复核」观察毫秒级闭环解决。
4. **工单 V2 中心**: 切换 Tab → 点击「验证硬门禁：模拟模型越权关闭」现场展示 `HTTP 403 / model_cannot_close_ticket` 与七要素可解释决策卡。
5. **动态专家与质量驾驶舱**: 依次展示 `not_executed` 诚实标注、`独立性未充分确认` 警告、`majority_vote_used: false` 裁决、10 维独立评估卡片、`predicts_acceptance: false` 及 5 大学科候选规则审签流程。
