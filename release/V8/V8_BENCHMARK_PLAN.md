# 《论衡 LunHeng》V8.0 真实科研验证基准体系规划（V8_BENCHMARK_PLAN）

## 一、核心原则：与 V7 39 案例冻结集严格分离

- **V7 冻结集（永久保留作回归基线）**：`v6_frozen_cases.json` (15) + `v7_multimodal_cases.json` (12) + `v7_cross_paper_cases.json` (12) = 39 案例，仅用于检验 V8 开发未引入任何 V7 退化。
- **V8 基准体系（独立演进、分任务统计）**：严禁用单一总分掩盖特定子任务的短板；每个基准必须附带数据来源、许可信息、样本规模、标注规则、执行脚本、原始 JSON 输出、失败案例与样本局限声明。

---

## 二、V8 七大基准规划与交付轮次

| # | 基准名称 | 轮次 | 数据来源与许可 | 核心分任务指标 |
| :---: | --- | :---: | --- | --- |
| 1 | **开放科研数据 Benchmark**（`v8_open_research_cases.json`） | **Round 1（本轮实现并实测）** | 真实联网采集的 Crossref (CC0 元数据)、arXiv (CC BY 4.0 / arXiv 许可)、PMC Open Access (CC BY 4.0 全文 XML) + 内置公开源稿 QASPER/CASIMIR（含刻意保留的不完整/元数据受限/多版本案例） | 按 8 类子任务分列统计：Precision、Recall、F1、FPR、无法核验比例 (`unverifiable_rate`)、人工复核率 (`human_review_rate`)、证据定位正确率 (`localization_accuracy`) |
| 2 | **多模态图表 Benchmark V2**（`v8_multimodal_v2_cases.json`） | **Round 1（本轮实现并实测）** | 团队原创 Apache-2.0 多形态科研图表集 + 公开 QASPER 实图，覆盖 11 类图表（含箱线图、森林图、Kaplan-Meier、双纵轴、显微图）+ 五段联合推理冲突 + 便携纯标准库降级场景 | 图表结构分类准确率、5 级数值溯源合规率（0 估算冒充原始数据）、五段联合冲突 Precision/Recall/F1、便携模式诚实降级率 |
| 3 | **跨论文证据网络 Benchmark V2**（`v8_cross_paper_v2_cases.json`） | **Round 1（本轮实现并实测）** | 开放许可论文元数据与公开全文片段（含真实矛盾、条件差异、样本群体差异、方法差异、统计口径差异、仅同名作者独立性未确认、同队列复用非独立案例） | 6 类冲突归因准确率、非朴素差异误判率（不把条件/群体差异误判为研究错误）、独立性判定准确率与 `independence_unconfirmed` 诚实率 |
| 4 | **科研质量分析 Benchmark** | Round 2 | 5 学科（生医/CS/工程/社科/自然）标注集 | 研究设计冲突、统计 8 要素分级、结论外推识别 |
| 5 | **Agent 协作与恢复 Benchmark** | Round 2 | 多专家动态选择 + 高风险独立反证 + 故障注入 | 专家选择精准度、重复调查减少率、同源去重率、真实成本/缓存命中率 |
| 6 | **用户工作流可用性 Benchmark** | Round 2（`Pending User Study`） | 三类科研作者标准无敏测试稿 | 任务完成率、定位耗时、人工确认边界理解度 |
| 7 | **安全与隐私回归 Benchmark** | Round 1 扩展 + Round 2 | V7 18 项不变量 + V8 外部 URL/重定向/恶意文件/DB 隔离对抗集 | 拦截率 100%、洁净稿误报率 0%、0 密钥泄露 |

---

## 三、回归门禁制度

任何涉及规则引擎、证据评分、适配器、多模态解析或 Agent 编排的提交，必须同时通过：
1. 本轮新增 V8 专项单元测试与 V8 Benchmark 回归；
2. V7 核心回归测试（证实 V7 既有功能零破坏）；
3. 零硬编码审计（严禁针对案例 ID 写 `if case_id == ...` 分支）。
