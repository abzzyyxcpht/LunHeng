# 03｜《论衡 LunHeng》Agent 技术创新说明

《论衡》不是简单的 Prompt 包装或单轮问答助手，而是围绕高风险科研场景在 Agent 架构层实现了六项具有实测代码支撑的系统级创新：

---

## 创新一：双轨证据护栏架构（Deterministic Truth + `VerbatimEvidenceRail`）
- 继承 `openjiuwen.core.single_agent.rail.AgentRail` 实现框架级 `VerbatimEvidenceRail`（`demo/prototype/jiuwen_rails.py`）；
- 所有模型输出引文必须通过精确/NFKC 规范化连续子串匹配回溯至原稿坐标，未命中原文的幻觉引文标记为 `span_unbound` 并自动隔离，绝不允许进入正式工单或报告。

## 创新二：动态专家路由与五阶段独立反证（反“伪独立性”与反多数决）
- `demo/prototype/expert_collaboration_v2.py` 基于研究学科、问题类型与风险等级动态构建专家有向无环图（Kahn 环检测）；
- 针对高风险主张强制启动**五阶段独立反证机制**与 **7 信号证据独立性审计**（识别同作者群、同数据集、同预印本演化链、转引二手文献等伪独立来源）；
- 当专家间存在证据冲突时，**严格禁止少数服从多数抹平反证**（`majority_vote_used: false`），保留分歧并移交人类作者裁决。

## 创新三：对齐 openJiuwen HyperAgent 理念的 9 态 SQLite WAL 长期科研任务中心
- `demo/prototype/long_task_center_v4.py` 实现 9 态严格状态机（`pending / planning / running / awaiting_human / paused / recoverable / completed / failed / cancelled`），终态非法跃迁直接返回 HTTP 400；
- 每个执行阶段落盘 SQLite WAL 检查点，经**真机 OS 强杀进程**（PID `50912 → 77140`）实测恢复后跳过已完成步骤、`duplicate_executions = 0`；
- 提供**纯状态驱动的主动跟进**（零虚假定时轮询）与**项目严格隔离的受治理经验沉淀**（候选区 → A/B 回归门禁 → 人类作者签核 → 可审计回滚）。

## 创新四：人类作者不可让渡主权门禁（Hard Authority Gate + 口头回复门禁）
- 模型或 AI 角色尝试关闭工单、批准长任务完成、回滚生产经验或晋升候选规则时，后端强制返回 **HTTP 403**；
- 在修订复核链路中，若作者仅提交口头解释而未实质修改稿件正文，系统保持工单未解决（`Resolved = 0`），防止“敷衍式回复”蒙混过关。

## 创新五：多模态图表 5 级溯源与跨论文 5 级访问边界
- `multimodal_figure_v2.py` 明确区分原始数据表、矢量精确值与光栅像素估算值，**绝不把图像估算值冒充实验原始数据**；
- `cross_paper_network_v2.py` 与 `AcademicCitationConnector` 严格区分开放全文、授权全文、仅摘要、仅元数据、受限访问 5 个权限等级，**绝不绕过付费墙，绝不将仅摘要文献标为“已完成全文验证”**。

## 创新六：异构多模型韧性网关 V4 与防篡改审计链
- `model_resilience_v4.py` 统一 6 大供应商 9 项契约与 10 类故障降级策略：HTTP 402 精准分类为外部计费阻塞（不污名化为模型能力失败），HTTP 429 有界指数退避重试，断网/超时/空响应平稳退回离线确定性轨道；
- 所有关键决策写入受 SQLite `UPDATE/DELETE` 防篡改触发器保护的 SHA-256 哈希链审计日志。
