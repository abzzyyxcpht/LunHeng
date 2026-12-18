# 《论衡 LunHeng》V8.0.0-rc.1 — 真实科研人员 User Study V1 执行手册

- **当前认证状态**：**`Pending User Study`**
- **真实参与人数**：`0` 人（所有人工可用性统计指标诚实保持 `null`，绝不将内部自动化测试或 Playwright E2E 冒充真实用户研究）
- **完整配套工具包**：
  - 研究协议：[`../V8_ROUND4_USER_STUDY_PROTOCOL.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/V8_ROUND4_USER_STUDY_PROTOCOL.md)
  - 12 项端到端任务书：[`../user_study/V8_ROUND4_USER_TASKS.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/user_study/V8_ROUND4_USER_TASKS.md)
  - 匿名反馈与量化打分表：[`../user_study/V8_ROUND4_USER_FEEDBACK_TEMPLATE.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/user_study/V8_ROUND4_USER_FEEDBACK_TEMPLATE.md)
  - 零虚构可用性报告框架：[`../user_study/V8_ROUND4_USABILITY_REPORT.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/user_study/V8_ROUND4_USABILITY_REPORT.md)

---

## 1. 参与者招募标准与伦理隐私保护

1. **推荐样本规模**：`8–12` 名具备真实论文投稿或审稿经验的科研人员，覆盖 5 大学科群（生命科学、临床医学、工程与计算机、物理/化学/材料、社会科学/心理学）与不同资历层级（硕士/博士生、博士后、青椒/PI）。
2. **知情同意与自愿退出**：实验前须签署简明知情同意书，明确说明评测目的、屏幕/操作计时采集范围及随时无条件退出的权利。
3. **严格匿名化与数据保护**：
   - 使用随机化代号（`P01` ~ `P12`），不采集姓名、学号、工号、邮箱或未发表涉密稿件；
   - 测试统一使用内置 CC BY 4.0 公开论文（QASPER / SciFact），若参与者希望试用个人草稿，仅限纯离线模式本地运行且实验后立即在参与者见证下清除临时数据目录。

---

## 2. 标准化 45 分钟测试执行流程

| 阶段 | 时长 | 操作内容 |
|---|---:|---|
| 1. 知情同意与环境准备 | 5 min | 交代任务边界（不替作者做决定、测试对象是工具而非参与者），打开干净免安装版 `论衡.exe` |
| 2. 12 项端到端闭环任务（Think-Aloud） | 25 min | 参与者独立完成 T01（建项目）→ T02（导 PDF）→ T03（定位原文）→ T04（跑质量分析）→ T05（读证据链）→ T06（启动专家协作）→ T07（对比独立反证）→ T08（处理工单）→ T09（局部修订）→ T10（定向复核）→ T11（核验审计链）→ T12（导出投稿报告） |
| 3. 量化评分与半结构化访谈 | 15 min | 填写反馈表：任务完成率、单任务耗时、求助次数、操作错误/放弃点、对“证据可信度”与“AI 自动化边界”的理解度、报告实用性评分 |

---

## 3. 数据汇总与分析模板

收集完成后，将原始匿名记录填入 `V8_ROUND4_USER_FEEDBACK_TEMPLATE.md` 的 CSV 区块，按任务计算：
- `Task Completion Rate = completed_without_fatal_block / N`
- `Median / P90 Task Duration (s)`
- `Assist Count & Error Taxonomy`（术语理解误差 / 按钮发现困难 / 门禁预期偏差）
- `Trust Calibration Score`（参与者能否准确区分“确定性核查事实”与“模型候选建议”）

所有结果汇总填入 `V8_ROUND4_USABILITY_REPORT.md` 并将状态由 `Pending User Study` 更新为真实样本结论（同时如实披露样本量与学科偏差）。
