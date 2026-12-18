# 《论衡 LunHeng》V8.0 Round 4 — 竞赛评委现场演示脚本（10 分钟全闭环）

- **演示原则**：100% 实时调用本机后端与 SQLite WAL 数据库；**0 Mock、0 预录假动画、0 外部网络硬依赖、0 API 费用依赖**；任何步骤均可由评委亲手点击验证。
- **推荐启动方式**：双击 `论衡-V8-Round4-Windows-x64-免安装.zip` 解压后的 `论衡.exe`，或运行 `python -m prototype.server --port 8770` 后在浏览器打开 `http://127.0.0.1:8770/`。

---

## 第一幕：进入工作空间 V3 并载入真实 CC BY 4.0 长论文（1.5 分钟）

1. 点击左侧导航栏 **「V8 工作台 V3」**，展示顶部 6 标签页持久化工作栏（阅读器 V3 / 工单 V2 中心 / 动态专家与独立反证 / 科研质量驾驶舱 / Agent 轨迹与 12 幕演示 / 长期任务中心）。
2. 在顶部下拉框选择 **`真实公开长论文：QASPER (NAACL 2021 · CC BY 4.0 · 12 页全文)`**。
3. **评委亮点**：页面展示原始 PDF 版权归属横幅与 `PDF SHA-256 核验=PASS`；切换阅读/审阅双栏比例，使用 `Ctrl+F` 搜索 `Table` 并前后跳转命中高亮，保持零闪烁与独立滚动。

## 第二幕：5 大学科科研质量审查与 EA-01~EA-12 精度进化（1.5 分钟）

1. 切换至 **「科研质量驾驶舱」**，展示 10 维质量评分、5 大学科版本化规则包（临床/生医/工程CS/物化材/社科心理）与 A/B/C 三级统计认识论分层。
2. 演示 **模型候选规则隔离区**：点击提交一条候选规则，展示其默认处于候选态（`enabled=false`、`unapproved_in_production=0`），绝不自动投入生产；必须经回归测试 + 人类作者审批后方可晋升。

## 第三幕：动态专家路由、5 阶段独立反证与非多数投票裁决（1.5 分钟）

1. 切换至 **「动态专家与独立反证」**，展示 Kahn DAG 环检测、按学科与风险动态选中的专家，以及明确标出 **`not_executed`** 的未调用专家（零伪造全员参与）。
2. 展示 **独立性审计徽章**（同源未独立时诚实显示 `独立性未充分确认`）以及 **`majority_vote_used: false`**（重大分歧绝不用简单多数决覆盖反证）。

## 第四幕：11 态工单 V2、10 要素可解释面板与口头回复硬门禁（2 分钟）

1. 切换至 **「工单 V2 中心」**，点击 **「测试模型尝试关闭（必返回 403）」** → 现场触发真实 HTTP 403 拦截（模型永不可越权关闭确定性工单）。
2. 点击展开 **「科研判断 10 要素可解释面板」**：重点指出 `hidden_chain_of_thought_fabricated: false` 与 `auditable_evidence_only: true`（绝不伪造隐藏思维链）。
3. 切回 **「阅读器 V3」** 右侧修订区：演示侧栏并排 Diff，先点击「仅口头说明提交复核」触发硬门禁（`Resolved=0`），再填入实质正文修改并运行最小必要定向复核。

## 第五幕：长期科研任务中心（openJiuwen HyperAgent / AgentOS 落地，2 分钟）

1. 切换至新增的第 6 标签页 **「长期任务中心」**（或按 `Ctrl+K` 搜索「长期科研任务中心」直达）。
2. 点击 **「模拟中断（WAL 断点）」** → 任务真实执行前 2 步后落盘中断为 `recoverable`（检查点=2），右侧「状态驱动主动跟进」立即基于数据库状态生成真实续跑提醒（0 虚假后台任务）。
3. 点击 **「从 WAL 断点恢复（零重复执行）」** → 任务复用前 2 步检查点推进至 `awaiting_human`，表格清晰显示全部步骤 **`执行次数 = 1`**、**`重复执行 = 0`**！
4. 点击 **「测试模型越权确认（必返回 403）」** → 现场返回真实 HTTP 403 拦截！
5. 点击 **「作者确认完成（人工终审）」** → 任务进入终态 `completed`，SHA-256 审计链 `valid=true`；展示受治理经验卡片 `external_training_allowed: false`、`cross_project_sharing_allowed: false` 与异构模型诚实状态 `Pending External API Credentials`。

## 第六幕：Agent 轨迹浏览器、12 幕自动演示与 4 种容灾降级（1.5 分钟）

1. 切换至 **「Agent 轨迹与 12 幕演示」**，展示 Kahn DAG 并行波次、工具调用清单与诚实模型遥测（`not_called_offline`、`tokens=null`、`cost=null`）。
2. 在下拉框展示 4 种容灾模式（标准离线 / 断网降级 / HTTP 402 余额不足降级 / SQLite WAL 中断恢复），点击 **「运行 12 幕 QASPER 真实论文演示」**，15 秒内呈现 `12/12 幕 PASS` 与 `WAL 演示账本有效=true`。
3. 附 CLI 一键复现：
   ```powershell
   python -m prototype.cli v8-demo-12act --mode fault_recovery_wal --paper qasper_2021
   python -m prototype.cli v8-benchmark-v4
   python -m prototype.cli v8-model-eval --mode full
   ```
