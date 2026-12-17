# 《论衡 LunHeng》V8.0 Next Generation — Round 2 系统架构文档

- **分支**: `feature/v8-round2`（独立 worktree：`v8-worktree/`，基于 V8 Round 1 提交 `73fc8bddee7108b3b5946b945ebf244dfc985224`）
- **V7.0.0 正式基线保护**: Tag `v7.0.0`（Commit `76a39cdc6a256dafab8b361a3153d16f57945e76`）、`release/V7/`、`决赛交付/DEMO-不爱吃冻梨队-论衡.zip` 及 V7 本地数据库均保持 **100% 不可变**。
- **架构定位**: 面向科研作者的 AI 原生科研质量智能分析、动态专家独立反证协作与投稿前修订验证研究工作空间。

---

## 1. 总体分层架构

```mermaid
flowchart TD
    UI["Research Workspace V3 (web/v8_workspace_v3.js + v8_workspace_v3.css)\nReader V3 双栏同步 | Ticket V2 11态中心 | Experts V2 工作区 | Quality V2 驾驶舱"]
    CLI["CLI 统一入口 (prototype/cli.py)\n7 个 Round 2 子命令 + v8-benchmark"]
    HTTP["本地 HTTP 服务 (prototype/server.py)\n严格回环绑定 127.0.0.1 · 403 权限/隐私门禁"]
    BRIDGE["V8 Unified API Bridge (prototype/v8_api_bridge.py)\n全链路编排 analyze / revise_recheck"]

    subgraph R2["V8 Round 2 三大核心引擎"]
        D["方向 D: Deep Scientific Quality Engine V2\nquality_rules/ (5大学科38条规则) + scientific_quality_v2.py\n11项研究设计 · 12项统计(A/B/C) · 6级主张 · 10维质量"]
        E["方向 E: Dynamic Expert Collaboration V2\nexpert_collaboration_v2.py\n7类专家契约 · Kahn DAG路由 · 5阶段独立反证 · 非多数投票裁决"]
        F["方向 F & 第10节创新引擎\nticket_workflow_v2.py (11态状态机 + SHA-256审计)\nresearch_innovations_v2.py (决策记忆 / 影响图 / 投稿就绪 / 7要素可解释卡)"]
    end

    subgraph R1["V8 Round 1 复用底座"]
        OR["Direction A: 开放科研溯源引擎"]
        MM["Direction B: 多模态科研图表 V2"]
        CP["Direction C: 跨论文科学证据网络 V2"]
    end

    DB[("SQLite WAL 持久化隔离库\nv8_quality_rules.sqlite3\nv8_expert_runs.sqlite3\nv8_workspace_v2.sqlite3")]

    UI --> HTTP
    CLI --> BRIDGE
    HTTP --> BRIDGE
    BRIDGE --> D
    BRIDGE --> E
    BRIDGE --> F
    BRIDGE --> CP
    D --> DB
    E --> DB
    F --> DB
    E -.可选复用.-> OR
    E -.可选复用.-> MM
```

---

## 2. 全链路闭环数据流（第 6 节要求）

1. **导入与解析**: 读取稿件（Markdown / TXT / LaTeX / DOCX / PDF / JSON 或内置五大学科演示稿）生成标准化段落结构与文档指纹。
2. **方向 D 深层科研质量分析 (`POST /api/v8/quality/analyze`)**:
   - 自动识别学科与研究类型（按研究类型自动豁免不适用规则，如观察性研究绝不强加 RCT 随机化要求）；
   - 执行版本化规则包（38 条内置规则 + SQLite WAL 启停/版本/冲突诊断/候选审签）；
   - 输出 11 项研究设计审查、12 项统计方法审查（严格区分 **A 确定性数学 / B 上下文方法疑点 / C 专业人工判断**）、6 级主张强度分类与 10 维独立质量评估（不折叠为跨学科单一机械总分）。
3. **方向 E 动态专家路由与独立反证 (`POST /api/v8/experts/*`)**:
   - `DynamicExpertRouter` 按问题类型、风险等级与预算约束动态选择 1–5 位专家，使用 Kahn 算法校验 DAG 无环，未调用专家显式标注 `not_executed`；
   - 高风险/关键问题自动升级触发 `IndependentCounterReviewEngine`（5 阶段盲态独立反证）；
   - `audit_expert_independence_v2` 强制审计模型后端、证据源与规则独立性，同源或离线单轨共识一律标记 **`独立性未充分确认`**；
   - `adjudicate_expert_conflicts_v2` 依据证据质量与适用条件综合裁决，**绝不使用简单多数投票**，保留未决分歧 (`disputed_preserved`)。
4. **方向 F 工单 V2 与阅读器 V3 联动 (`POST /api/v8/tickets`, `/api/v8/workspace/pipeline`)**:
   - 自动汇总质量引擎与专家意见生成去重且带依赖图的 11 态工单 V2；
   - 每条工单均配有 **7 要素可解释研究决策卡**；
   - 作者在阅读器 V3 定位原文、编辑段落并实时预览红删绿增 Diff 与 **Scientific Revision Impact Graph（7 类传播目标 + 最小必要定向复核计划）**；
   - 仅当提交实质修订、定向复核通过且经 `actor='author'` 显式确认后，工单方可进入 `Resolved`；**模型/Agent/系统尝试关闭工单恒返回 HTTP 403，仅口头回复维持 `Unresolved`**。
5. **证据网络更新、决策记忆沉淀与审计导出**:
   - 修订后自动刷新跨论文证据网络 V2、写入严格项目隔离的 **Research Decision Memory**（`external_training_allowed=0`, `cross_project_sharing_allowed=0`），更新 **Submission Readiness Intelligence**（`predicts_acceptance=False`, `acceptance_probability=None`），并输出 SHA-256 哈希链审计日志与 Markdown 科研质量报告。

---

## 3. 持久化与事务隔离设计

| SQLite WAL 数据库 | 负责模块 | 核心安全与可靠性保障 |
|---|---|---|
| `v8_quality_rules.sqlite3` | `quality_rules/__init__.py` | 规则版本历史、冲突检测、候选规则区强制 `status='candidate', enabled=0`，仅 `reviewer='author'` 且 `regression_passed=1` 可晋升 |
| `v8_expert_runs.sqlite3` | `expert_collaboration_v2.py` | 幂等键 (`idempotency_key`) 校验、步骤级断点暂停/恢复 (WAL Checkpoint)、实测遥测账本（离线 Token/费用恒 `null`） |
| `v8_workspace_v2.sqlite3` | `ticket_workflow_v2.py` & `research_innovations_v2.py` | 触发器保护的只追加 SHA-256 `ticket_audit_log`（禁止 UPDATE/DELETE）、严格按 `project_id` 隔离的 `research_decision_memory_v2`（SQLite `CHECK` 约束禁止外部训练与跨项目共享） |

---

## 4. 前端防闪烁与响应式架构 (`web/v8_workspace_v3.js` & `web/v8_workspace_v3.css`)

- **持久外层壳 (Persistent Shell)**: `#workspace-v3-tab` 内的 `.v8w-shell`、顶栏控制条、四视图 Tab 栏仅挂载一次；切换视图与触发后端操作仅局部更新 `#v8w-status-slot`、`#v8w-notif-slot` 与 `#v8w-main-slot`，并保存焦点元素、光标选区及双栏独立滚动位置（`#v8w-left-scroll` / `#v8w-right-scroll`）。
- **单根事件委托**: 整个工作区仅绑定 1 套根级 `click` / `input` / `change` / `mouseup` 监听器，杜绝重复绑定或节点销毁导致的按钮闪烁。
- **零溢出响应式**: 在 1440px / 1280px / 1024px / 768px / 390px 五类视口下均经 Playwright 实测 **0px 水平溢出**，功能字号严格 `>=12px`，延续现代冷调中性色 Porcelain Ink / Obsidian Atelier 设计系统。
