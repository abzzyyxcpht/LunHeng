# 《论衡 LunHeng》V8.0 Round 4 — 产品可用性验证报告 (Usability Report V1)

> **真实外部用户研究状态**：**`Pending User Study`**  
> **严格真实性声明**：截至本报告生成时刻（V8 Round 4 封版阶段），**尚未招募或开展任何外部真实科研人员参与的实证测试**。下文第一部分所有人类参与者指标均如实记录为 `0` / `null`（绝不虚构参与者数量、耗时、完成率或访谈评语）；第二部分独立记录本轮工程团队通过真实浏览器 Playwright 与视觉审校完成的 **研究前工程启发式 UX 审计（Pre-Study Engineering UX Audit）**，两者严格隔离、绝不混同。

---

## 一、外部真实科研人员研究结果汇总（`Pending User Study`）

| 核心用户研究指标 | 当前实测值 | 状态说明 |
|---|---:|---|
| 外部真实参与者数量 (`participants_n`) | **0** | `Pending User Study`（研究协议、12 任务脚本与记录表已就绪） |
| 覆盖角色与经验层级 | `null` | 计划招募 5 大学科博士生 / 博士后 / PI（目标 N ≥ 10） |
| 端到端任务完成率 (`task_completion_rate`) | `null` | 待真实实验采集 |
| 单任务平均耗时 (`mean_task_time_sec`) | `null` | 待真实实验采集 |
| 用户主动求助次数 (`assistance_requests`) | `null` | 待真实实验采集 |
| 操作错误率 (`operation_error_rate`) | `null` | 待真实实验采集 |
| 误解与放弃节点 (`misunderstanding_abandonment_nodes`) | `null` | 待真实实验采集 |
| 证据可信度与 Agent 边界信任校准正确率 | `null` | 待真实实验采集 |
| 投稿准备报告可用性评分 (1–5 / SUS) | `null` | 待真实实验采集 |

**可直接执行的研究工具包**：
- 研究方案与伦理规范：`release/V8-Round4/V8_ROUND4_USER_STUDY_PROTOCOL.md`
- 12 项端到端任务脚本：`release/V8-Round4/user_study/V8_ROUND4_USER_TASKS.md`
- 匿名记录与问卷模板：`release/V8-Round4/user_study/V8_ROUND4_USER_FEEDBACK_TEMPLATE.md`

---

## 二、研究前工程启发式 UX 审计与体验打磨（非人类用户研究）

在邀请真实科研人员测试前，工程团队围绕用户研究 9 项核心可用性检查点，结合真实 Chromium 浏览器自动化验收与 5 视口截图逐帧审校，完成以下实质改进与核验：

| 检查维度 | 审计发现 | Round 3 / Round 4 实际改进与验证 |
|---|---|---|
| **首次打开理解成本** | 顶部工作台横幅原仅提供静态描述，缺少直接进入长期科研任务与真实公开长论文的清晰主路径 | 顶部直接提供真实 CC BY 4.0 长论文（QASPER 12 页 / SciFact）一键载入与「一键全链路质检与反证」主按钮；新增「长期任务中心」直观呈现任务进度与待确认提醒 |
| **阅读器与工单切换** | 切换不同稿件时若未按 `manuscript_key` 过滤工单，旧稿件工单会短暂混入当前右侧栏 | 已修复 `refreshTicketsMetadata()` 强制透传 `manuscript_key`，点击工单直达原文段落并平滑居中高亮，保留 `Alt+←/→` 历史回溯 |
| **证据定位与长文体验** | 50K 字符长论文阅读需要灵活分配左右栏宽度并支持搜索命中逐条跳转 | 上线双栏宽比切换（1:1 / 1.6:1 / 1:1.5）、搜索命中计数器与上下跳（`.active-hit`）、结构化 `Table/Figure/p/F1` 徽标、行内/双栏并排 Diff 与独立滚动进度记忆 |
| **质量问题与 10 要素理解** | 10 要素判断面板第 1 项此前未兼容读取 `original_claim.text`，导致原文论断偶发显示 `—` | 已修复字段映射并经 Playwright 截图二次核验；明确展示 `hidden_chain_of_thought_fabricated: false` 与 `raw_data_verified: false` |
| **多专家比较与边界提示** | 离线多专家同源一致容易误导用户以为获得独立背书 | 显式并列展示「已执行专家」与「`not_executed` 未调用专家及理由」，醒目提示「独立性未充分确认」与 `majority_vote_used: false` |
| **作者专属确认权** | 需确保用户明确理解模型不可关闭工单、口头说明不可跳过证据复核 | 工单 V2 顶部增设八问题一屏速览与 11 态状态释义；提供一键实测「模型越权关闭 → HTTP 403」与「仅口头回复 → Unresolved」验证按钮 |
| **空状态 / 加载 / 错误 / 断网状态** | 需保障各标签页在空数据、引擎执行中、HTTP 403/400 错误与断网降级下均有清晰中文反馈且不白屏、不闪烁 | 保持外框 `.v8w-shell` DOM 持久化（零点击闪烁）；统一通知中心记录所有异常与降级事件；支持 4 种容灾模式现场演练 |
| **视觉风格与响应式适配** | 须严格维持现代冷调中性色与可读性，保留既有 Logo，杜绝泛黄复古风格与窄屏溢出 | 经 Chromium 实测 `1440px` / `1280px` / `1024px` / `768px` / `390px` 全部 `0px` 横向溢出、0 非预期控制台错误、0 HTTP 5xx |
