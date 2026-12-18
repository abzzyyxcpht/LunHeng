# 《论衡 LunHeng》V8.0 Round 4 Release Notes

- **版本**：`v8.0.0-round4`（隔离开发分支 `feature/v8-round4-release-readiness`，基于 V8 Round 3 `37ec5ae17449f63dd8b80a968c1ae57443c8baf3`）
- **发布日期**：`2026-12-18`
- **V7 兼容性与隔离保障**：与已封版提交的 `v7.0.0`（`76a39cdc`）完全隔离共存（独立目录、独立注册表键 `LunHeng.Desktop.V8`、独立交付目录 `release/V8-Round4/`）。

---

## 核心升级亮点

### 1. 对齐 openJiuwen HyperAgent / AgentOS 理念：长期科研任务中心（工作台第 6 标签页）
- 新增基于 SQLite WAL 的 **9 态严格有限状态机**（`pending` → `planning` → `running` → `awaiting_human` / `paused` / `recoverable` → `completed` / `failed` / `cancelled`），已通过真机 OS 强杀进程（`PID 50912 → 77140`）恢复实测，步骤级断点复用实现 **`0` 次重复执行**。
- 新增**状态驱动主动跟进引擎**（聚合未确认工单、待审长任务、修订未复核、未解决质量阻塞与可恢复中断任务，零虚假后台轮询、零未经授权外发）。
- 新增**项目严格隔离的受治理经验沉淀**：模型产出经验仅落入候选区，须通过 A/B 回归门禁并由人类作者显式签核（模型越权审批/回滚均被 HTTP 403 阻断），支持作者一键审计回滚。
- 全面接入 HTTP API、CLI（`v8-tasks`）、快捷键面板（`Ctrl+K`）与持久化无闪烁 6 标签科研工作台。

### 2. Round 3 12 项历史算法弱点彻底修复与 Benchmark V4（48/48 PASS）
- 面向 `EA-01` ~ `EA-12`（5 项 P0 + 7 项 P1）全部采用**通用科研算法与规则工程修复**（跨学科主次评分、范围与百分比 100x 归一化、置信区间与 p 值二分谬误识别、NFKC 连字精确引文回溯、多图跨章节溯源与 7 信号证据独立性判定）。
- 完整保留 4 份冻结 Round 3 原始基准与失败记录（SHA-256 逐字节一致）；重放 V3 14 例工作流将 FPR 从 `0.1429` 降至 `0.0000`，新增 12 例历史弱点回归与 10 例跨五大学科新难题，**48/48 全部通过**，独立反作弊审计 0 处 case-ID 硬编码。

### 3. 异构多模型韧性网关 V4 与诚实离线降级边界
- 统一覆盖 6 大供应商（Anthropic / DashScope / DeepSeek / MiniMax / ModelArts / OpenAI-Compatible）9 项适配契约（请求/响应校验、超时、429 有界退避、9 类错误分类、Token/费用记账、外发隐私门禁、防篡改 SHA-256 审计链）。
- 10 项受控故障注入场景 **10/10 PASS**：HTTP 402 明确归类为 `external_billing_blocked_402`（不计作模型能力缺陷），断网/超时/空响应/越权关单均平稳降级且不影响确定性规则核查；在未达 `>=2` 有余额供应商前诚实标注 `Pending External API Credentials`（`0` 付费调用 / `$0.00`）。

### 4. Windows 11 双形态独立发行与真机洁净加固
- 统一构建免安装便携 ZIP（`199.85 MB`）、NSIS 用户级安装程序（`180.02 MB`）与 MinGW-w64 原生无时间戳启动器 `论衡.exe`（`76,288 B`）。
- 实机测试捕获并根治两项生产缺陷：独立打包运行时 `studio-sdk` 挂载缺失、以及 `evaluate_submission_readiness_v2` 漏传 `venue_db_path` 导致的程序目录残留 `projects.sqlite3`。
- 另补强 `jiuwen_swarm.py` 对打包版 `runtime/python.exe` 与跨 worktree `.workswarm-venv` 的自动发现。
- 实机验证覆盖中文+空格路径、原生 GUI 启动、端口占用、重启持久化、静默卸载 **0 程序残留**、9 份 SQLite DB 逐字节保留与重装无缝读取。

### 5. openJiuwen 生态资产 7 套洁净认证与 User Study V1 协议工具包
- 全部 7 套 Agentic Hub 资产（覆盖 Plugin / Skill×2 / SwarmSkill / Connector / Expert / Expert Team 全 6 类）在隔离沙箱 **7/7 PASS**，0 密钥/0 本地路径/0 缓存残留（待本人登录上传）。
- 交付独立可复用的上游通用候选补丁 **`ToolBudgetAuditRail`**（`openjiuwen/core/single_agent/rail/tool_budget_audit.py`，4/4 pytest PASS，本地待审阅）。
- 交付完整零虚构 **User Study V1** 研究协议、12 项端到端任务书与反馈模板（`Pending User Study`）。
