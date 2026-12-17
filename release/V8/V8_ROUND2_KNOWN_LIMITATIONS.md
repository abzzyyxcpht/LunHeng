# 《论衡 LunHeng》V8.0 Next Generation — Round 2 已知限制与诚实边界声明

本文件遵循绝对诚实原则，清晰界定 V8 Round 2 当前真实能力边界与尚未完成的外部事项，绝不隐瞒或过度承诺。

---

## 1. 科研能力边界（设计如此，亦为当前技术边界）

1. **原始统计数据不可得时的验证上限**:
   - 当作者仅提交论文本体而未提交逐行原始实验数据时，统计模块仅能执行 **A 类确定性数学一致性复算**（如分组样本之和、百分比与分数换算、P 值范围）与 **B 类上下文方法疑点提示**（如多重比较、缺失数据、效应量缺失）。
   - 对于正态性假设、方差齐性、完整回归模型诊断等依赖原始数据的项目，系统始终标记 `raw_data_verified=False` 与 `not_recomputable`，**绝不声称已验证原始统计结果**。
2. **离线确定性专家协作的独立性边界**:
   - 在默认的 `offline_deterministic` 模式下，7 类科研专家与 5 阶段独立反证引擎共享同一本地稿件输入与确定性规则库，不发起外部异构大模型 API 调用；因此系统**一律诚实标注 `独立性未充分确认`**，绝不将同源多角色输出包装为"多份独立证据"。
3. **规则与词法分析的开放世界泛化边界**:
   - V8 Round 2 独立基准包含 20 例质量样本（5 大学科各 4 例）与 16 例专家协作样本，均为受控验证集；其在更广泛跨语种、复杂 PDF 双栏公式排版、隐含语义反讽及长篇补充材料上的表现，仍需更大规模外部真实稿件持续验证。
   - 在质量基准的 `biomedical` / `engineering_cs` / `social_psych` 三个学科中，`uncertainty_calibration = 0.750`，表明不确定性分层阈值仍有细调空间。
4. **绝不替代同行评审与作者学术责任**:
   - 本系统不预测期刊录用概率（`predicts_acceptance=False`, `acceptance_probability=None`）、不指控学术不端（`misconduct_claimed=False`）、不自动改写原文（`auto_rewrite_applied=False`）、不允许模型或 Agent 关闭工单。

---

## 2. 外部阻塞与待办事项（诚实标注）

| 事项 | 当前状态 | 真实原因与说明 |
|---|---|---|
| 在线异构多模型横向对比评测 | **Blocked (External)** | MiniMax 账户余额返回 HTTP 402；其余第三方云端模型（OpenAI / DeepSeek / Claude 等）尚未在本机配置可用 API Key。所有离线运行严格报告 `actual_model_calls=0`, `actual_tokens=null`, `actual_cost_usd=null`。 |
| 真实科研作者用户研究 | **Pending User Study** | 尚未组织外部科研人员开展盲态对照可用性实验，所有 UX 指标均来自自动化 Playwright 实测与人工视觉审计，绝不虚构用户评分或反馈。 |
| V8 独立 Windows EXE / NSIS 安装包构建 | **Deferred to V8 Release** | V8 Round 2 当前运行于独立分支 `feature/v8-round2` (`v8-worktree/`)，按要求未重打或覆盖已正式封版提交比赛的 V7.0.0 Windows 发行物与比赛 ZIP。 |
| 上游 openJiuwen PR / Agentic Hub 人工上传 | **Pending Manual Action** | 涉及 GitHub CLA / 平台协议签署与账号登录，必须由团队成员亲自确认并操作；本轮未擅自推送上游 PR 或代签任何协议。 |
