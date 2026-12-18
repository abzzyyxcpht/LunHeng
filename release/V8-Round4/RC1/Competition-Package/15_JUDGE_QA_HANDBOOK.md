# 15｜《论衡 LunHeng》常见评委高频深挖 Q&A 实证手册（15 问）

每一条回答均严格锚定真实源码路径、接口行为与机读实测回执，确保现场经得起技术追问与代码抽查。

---

### Q1. 《论衡》究竟解决什么实际问题？
解决科研作者在论文投稿前与返修期面临的**隐蔽数据/统计矛盾、过度断言、引文失真、同源伪独立印证与跨多轮修订状态割裂**五大痛点，把零散的人工自查升级为可溯源、可复核、可审计的完整科研质量工作台。

### Q2. 为什么不是普通的 AI 聊天机器人？
普通聊天机器人是单轮“你问我答”的文本生成器，无确定性复算、无防幻觉护栏、无状态持久化和权限边界。《论衡》具备 **Track A 确定性计算内核**、**`VerbatimEvidenceRail` 逐字证据护栏**、**11 态工单与口头敷衍硬拦截**、**WorkSwarm 多专家独立反证**以及 **9 态 SQLite WAL 长期任务中心**，哪怕完全断开大模型仍可完成全部核心确定性核查。

### Q3. Agent 的技术创新究竟体现在哪里？
体现在 6 项可验证工程架构：① 继承 `AgentRail` 的逐字引文防幻觉与预算护栏；② Kahn DAG 动态专家路由 + 五阶段独立反证 + 7 信号反伪独立性审查（禁多数决抹平冲突）；③ 9 态 SQLite WAL 长期任务中心与真机强杀零重复恢复；④ HTTP 403 作者主权硬门禁 + 口头回复不关单门禁；⑤ 多模态图表 5 级溯源与跨论文 5 级权限；⑥ 异构模型 6 供应商 9 契约与 10 类故障降级。

### Q4. openJiuwen 在系统中发挥了什么真实作用？
不是挂名贴标，而是深度嵌入 4 层真实代码：
- `openjiuwen.core.workflow`（`jiuwen_adapter.py` / `jiuwen_semantic.py` / `jiuwen_counterevidence.py`）编排多步工作流；
- `openjiuwen.core.single_agent.rail.AgentRail`（`jiuwen_rails.py`）被继承实现 `VerbatimEvidenceRail`；
- `openjiuwen.core.foundation.tool.LocalFunction`（`jiuwen_investigator.py` 及 2 套生态资产）将确定性核查注册为标准工具；
- `openjiuwen.core.common.logging` 与 `ProviderType` 分别用于隐私日志控制（`privacy_logging.py`）和异构模型统一适配（`model_resilience_v4.py`）。

### Q5. WorkSwarm 如何参与多专家协作？
在 `demo/prototype/swarmflow/lunheng_review_flow.py` 中使用真实 `workswarm 0.2.7` / `openjiuwen 0.1.19` 的 `SwarmFlow` 原语（`map_parallel` / `phase` / `human` / `verify` + journal/WAL），由 `jiuwen_swarm.py` 拉起隔离子进程（`swarm_worker.py` / `swarm_agentic_worker.py`）执行双轨盲审、一票否决交叉质询与人工暂停恢复，且剥离外网访问权限。RC1 实测 `runtime_status()` 返回 `available: True`。

### Q6. 多专家意见是否真的独立？如何防止“同一来源套壳充当多名专家”？
`demo/prototype/expert_collaboration_v2.py` 内置 **7 信号反伪独立性审计**（检测作者群重合、同一数据集/代码库、同一预印本演化链、转引同一二手来源等），在 `V8-V4-09` 中实测返回 `independence_verified: false`、`independent_consensus_allowed: false`、`majority_vote_used: false`，强行阻断伪共识并保留分歧移交人类作者。

### Q7. 如何防止 AI 幻觉和错误引用？
双重机制：① `VerbatimEvidenceRail` 强制校验每条引文在原文中的精确/NFKC 连续子串匹配，未命中原文的引文标记为 `span_unbound` 隔离（`REG-R3-EA12` 回归验证连字匹配与伪造引文拦截）；② 确定性事实（Track A）与模型候选建议（Track B）物理隔离，模型不能覆盖确定性计算结论。

### Q8. 模型能否越权关闭工单或自动批准任务？
**绝对不能。** 后端对 `POST /api/v8/tickets`（关闭工单）、`POST /api/v8/tasks`（审批长任务、回滚经验）与候选规则晋升均实施**硬权限门禁**：一旦 `actor == "model"`，服务端直接返回 **HTTP 403** 并写入防篡改审计日志（RC1 烟测与 Stage 2 深度认证均现场实测通过）。

### Q9. 评委不配置 API Key 能否完整体验？
**可以，100% 离线零密钥完整运行。** 打包的 Windows 便携版和安装程序内置真实 CC BY 4.0 论文（QASPER / SciFact），评委无需配置任何环境变量或网络即可完整跑通 10 步闭环；在线模型界面诚实显示 `Pending External API Credentials`（`0` 调用 / `$0.00`）。

### Q10. 长期任务如何实现断点恢复？
`demo/prototype/long_task_center_v4.py` 基于 SQLite WAL 模式持久化任务 9 态状态机与步骤检查点（`checkpoints` 表）。当任务中断或进程异常退出时状态落盘为 `recoverable` / `paused`，重启后读取已提交检查点从下一未完成步骤继续执行。

### Q11. 如何证明恢复后任务没有重复执行？
在 Stage 2 真机深度认证（`verify_v8_round4_1_long_task_hardening.py`）中，我们实际调用 `proc1.kill()` **强制终止操作系统进程**（PID `50912`），随后拉起全新进程（PID `77140`）执行 WAL 恢复：实测 `PRAGMA integrity_check == "ok"`、`step_1_quality_v2` 与 `step_2_expert_collab_v2` 直接复用、**`duplicate_executions == 0`**，机读回执留档于 `v8-round4-1-long-task-cert-receipt.json`。

### Q12. Benchmark 48/48 是否存在针对 case_id 的硬编码作弊？
**绝不存在，且经过独立自动化反作弊审计（`audit_v8_round4_1_benchmark_integrity.py`）**：① 静态扫描 6 个核心引擎，0 处 case-ID 硬编码；② 动态随机化 `case_id` 为 UUID 后正负例结果完全稳定；③ 对负例正文注入真实缺陷后判定立即从 `False` 翻转至 `True`；④ 4 份冻结 V3 原始基准 SHA-256 逐字节未动；⑤ 零分母分层严格返回 `null`。

### Q13. 如何保护未发表论文的科研数据与隐私安全？
① 默认仅监听 `127.0.0.1`、100% 本地离线运行；② 外发模型前须用户显式勾选授权（否则 HTTP 400）并自动脱敏邮箱/ORCID/作者/机构；③ API 密钥由 Windows DPAPI 本机加密存储在工作区之外；④ 13 个安全域全量对抗通过（含恶意 PDF/DOCX/SVG/XXE/SSRF/Prompt Injection/跨项目隔离/SQLite 审计表防篡改触发器）；⑤ 程序目录零 SQLite 写入，卸载安装版保留全部 9 个用户数据库。

### Q14. 与现有科研工具（如 PaperQA2、Grammarly、普通审稿 Prompt）相比有什么本质不同？
PaperQA2 侧重文献检索问答，Grammarly 侧重语言润色，普通审稿 Prompt 缺乏事实锚定与状态治理。《论衡》定位于**投稿前可审计科研完整性治理平台**：结合了无编译源稿确定性复算、跨图表/跨论文可溯源证据网络、防伪独立性多专家反证、口头回复硬门禁与 HyperAgent 长期 WAL 任务恢复，且严格不替代同行评审、不预测录用概率。

### Q15. 其他 openJiuwen 开发者如何复用我们的生态资产？
我们已将核心通用能力零 UI 解耦为 **7 套独立 ZIP 生态包**（覆盖 Plugin / Skill / SwarmSkill / Connector / Expert / Expert Team 全 6 类，Apache-2.0 协议，均自带 `SKILL.md`、依赖声明与 `scripts/verify_*.py` 独立验证脚本），解压后即可按标准 `AgentRail` / `LocalFunction` / `SwarmFlow` / MCP 接入任意领域（法律合同、财报审计、医疗质控、代码评审）；此外还沉淀了 `agent-core` 日志 PR `#3731` 与通用 `ToolBudgetAuditRail` 上游候选补丁。
