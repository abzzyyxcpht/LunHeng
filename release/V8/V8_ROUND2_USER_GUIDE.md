# 《论衡 LunHeng》V8.0 Next Generation — Round 2 用户使用指南

本指南面向科研作者与评审人员，介绍如何在独立工作树 `v8-worktree/` 中启动并体验 V8 Round 2 全链路科研工作台。

---

## 1. 本地启动方式（不干扰 V7.0.0 正式基线）

在 Windows PowerShell 中进入 `v8-worktree/demo/` 目录并启动本地服务：

```powershell
Set-Location 'e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\v8-worktree\demo'
& 'e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\demo\.venv\Scripts\python.exe' -m prototype.server --port 8780
```

随后在浏览器打开 `http://127.0.0.1:8780/`，点击左侧导航栏或顶栏快捷按钮 **「V8 工作台 V3」** 即可进入完整工作空间。

---

## 2. 研究工作空间 V3 四大核心视图

### 2.1 阅读器 V3（双栏同步科研阅读器）
- **顶栏稿件与学科切换**: 支持在 3 套内置多学科科研示例稿（临床医学 / 工程与计算机 / 社会心理学）以及主工作台已导入稿件之间一键切换，点击 **「一键全链路质检与反证」** 立即执行后端全链路引擎。
- **左栏原文 + 章节目录**: 支持折叠目录、全文实时搜索（`Ctrl+F`）、段落筛选（全部 / 仅含问题 / 仅已修订）、跳转历史回退与前进（`Alt+←` / `Alt+→`）。
- **划词选区工具栏**: 在左栏段落中拖拽选中任意文本（`>=6` 字符），自动弹出操作栏，支持一键 **基于选区创建工单 V2**、**针对选区发起独立反证** 或 **复制引用坐标**。
- **右栏联动（同步工单 / 修订 Diff 与影响图 / 可解释研究决策）**:
  - 点击任意工单的「定位原文」即平滑滚动并高亮左栏对应段落；
  - 切至「修订 Diff 与影响图」在线编辑段落（实时本地自动保存草稿，整页刷新可恢复），实时预览红删绿增 Diff 与 **Scientific Revision Impact Graph**；
  - 点击 **「提交实质修订并定向复核」** 仅重跑受影响规则与工单；点击 **「测试：仅口头回复」** 可现场验证口头说明绝不能关闭需证据核验工单的硬门禁。

### 2.2 工单 V2 中心（11 态科研问题处理中心）
- 按 11 种状态、风险等级、待作者确认、含专家分歧多维筛选与排序，查看自动聚类与依赖摘要及 SHA-256 审计链校验状态。
- 右侧详查区支持合法状态机流转、安全撤销上一步（拒绝撤销已解决终态），并提供 **「验证硬门禁：模拟模型越权关闭」** 按钮（现场返回 HTTP 403 拦截提示）及 **七要素可解释研究决策卡**。

### 2.3 动态专家与独立反证工作区
- 支持输入任意研究议题与风险等级，分别执行 **动态路由预览**、**多专家协作** 与 **五阶段独立反证**。
- 页面透明展示已执行专家（13 字段逐字证据契约）与未调用专家（显式标注 `not_executed` 与跳过原因）、强制性 **`独立性未充分确认`** 警告、非多数投票冲突裁决结果（`majority_vote_used: false`）以及诚实模型遥测（离线模式 Token/费用恒为 `null`）。

### 2.4 科研质量驾驶舱 V2
- 查看 **10 维独立科研质量评估矩阵**（拒绝跨学科单一总分）、**11 项研究设计审查表**、**12 项 A/B/C 统计审查表**、**6 级主张强度**与 **投稿就绪智能**（显式声明 `predicts_acceptance: false`）。
- 支持在线预览或导出 Markdown 科研质量报告，浏览与启停 5 大学科 38 条生产规则，演练 **模型候选规则隔离 → 回归测试 → 作者审批（模型审批返回 403）** 治理流程，并查看严格项目隔离的 **Research Decision Memory**。

---

## 3. CLI 命令行参考（与 Web 共享同一引擎）

在 `v8-worktree/demo/` 目录下可执行全部 7 个 Round 2 命令及基准命令：

```powershell
$PY = 'e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\demo\.venv\Scripts\python.exe'
& $PY -m prototype.cli v8-quality-rules
& $PY -m prototype.cli v8-quality-analyze --discipline clinical
& $PY -m prototype.cli v8-quality-report --discipline engineering_cs --markdown quality_report.md --force
& $PY -m prototype.cli v8-expert-route --discipline clinical --risk high
& $PY -m prototype.cli v8-expert-review --discipline clinical --risk high
& $PY -m prototype.cli v8-counter-review --discipline clinical --risk high
& $PY -m prototype.cli v8-expert-trace --budget
& $PY -m prototype.cli v8-benchmark --suite round2
```
