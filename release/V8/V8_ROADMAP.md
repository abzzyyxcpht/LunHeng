# 《论衡 LunHeng》V8.0 Next Generation 研发路线图与优先级评估（V8_ROADMAP）

- **研发定位**：从“单篇稿件投稿前核查工作台”进化为“理解科研证据、连接多篇研究、识别复杂矛盾、辅助修订并持续验证科研质量的可信研究工作空间”。
- **开发策略**：严禁六大方向无序并行铺空壳；遵循 **“先开放证据与核心引擎深化 → 再质量与协作演进 → 最终全工作空间体验整合”** 的分轮交付节奏。

---

## 一、六大研发方向优先级与工作量评估

| 方向 | 名称 | 优先级 | 交付轮次 | 核心价值与交付判定标准 | 预估工程量 |
| :---: | --- | :---: | :---: | --- | :---: |
| **Phase 0** | **V8 独立研发基线与治理框架** | **P0** | **Round 1（本轮）** | 独立 Git worktree `feature/v8-next-generation`、全仓审计、架构图、基准/安全/用户研究方案 | 中（已完成） |
| **方向 A** | **开放科研数据验证引擎** | **P0** | **Round 1（本轮交付）** | 离开 39 例冻结集，以 Crossref / arXiv / PMC OA / OpenAlex 可插拔适配器 + 真实开放论文快照 + 独立分任务开放 Benchmark 证明真实开放数据适应能力 | 高 |
| **方向 B** | **多模态科研图表引擎 V2** | **P0** | **Round 1（本轮交付）** | 扩展至 11 类科研图表结构、5 级数值恢复溯源、Figure→Claim→Results→Methods→Conclusion 五段联合推理、纯标准库便携 PNG/JPEG 轻量分析与多模态 Benchmark V2 | 高 |
| **方向 C** | **跨论文科研证据网络 V2** | **P0** | **Round 1（本轮交付）** | 构建 8 层实体证据网络、6 类非朴素冲突归因（结果不同≠研究错误）、多信号独立性分析（含“独立性未确认”）、交互式渐进图谱 API 与跨论文网络 Benchmark V2 | 高 |
| **方向 D** | **科研质量智能分析引擎** | **P1** | **Round 2** | 研究设计前后一致性（问题/假设/纳排标准/方法）、统计报告 8 要素分级、结论外推边界、5 学科版本化规则包与质量 Benchmark | 中高 |
| **方向 E** | **Agent 协作与自主任务系统 V2** | **P1** | **Round 2** | 7 类专家角色动态路由、证据驱动输出契约、高风险独立反证交叉审查（同源不计独立证据）、真实成本/缓存命中率/重试统计 | 中高 |
| **方向 F** | **产品体验全面升级（工作空间/阅读器 V3/工单 V2/图谱 V2）** | **P1** | **Round 1 接入 + Round 2 重构** | Round 1 完成 V8 开放验证/多模态 V2/证据网络 V2 真实端到端交互界面（零空壳）；Round 2 完成阅读器 V3 双栏图文联动、工单工作台 V2 与信息密度重构 | 高 |

---

## 二、阶段里程碑（Phase 0 → Phase 7）

1. **Phase 0（本轮已完成）**：保护 V7.0.0，建立 `feature/v8-next-generation` 隔离 worktree，产出 `V8_BASELINE.md`、`V8_ROADMAP.md`、`V8_ARCHITECTURE.md`、`V8_BENCHMARK_PLAN.md`、`V8_SECURITY_PLAN.md` 与 `operations/user-study-protocol.md`。
2. **Phase 1（本轮交付 — Direction A）**：实现 `open_research_provenance.py`、`open_research_adapter.py`、`open_dataset_benchmark.py`，通过真实联网获取合法开放科研记录（Crossref / arXiv / PMC OA）生成带完整来源许可的开放验证快照与独立分任务 Benchmark。
3. **Phase 2（本轮交付 — Direction B）**：实现 `multimodal_figure_v2.py`（11 类图表、5 级数值溯源、五段联合推理、纯标准库便携 PNG/JPEG 分析）与 V8 多模态 Benchmark V2。
4. **Phase 3（本轮交付 — Direction C）**：实现 `cross_paper_network_v2.py`（8 层证据网络、6 类冲突归因、多信号独立性分析、渐进式图谱查询）与 V8 跨论文网络 Benchmark V2。
5. **Round 1 端到端集成验收（本轮交付）**：通过 `v8_api_bridge.py`、`/api/v8/*`、`cli.py`（V8 子命令）与前端 `v8_research_engine.js/.css` 打通完整端到端演示链路，执行 V8 专项测试 + V7 兼容性回归 + Playwright 端到端实测，交付 `release/V8/validation/v8-round1-test-report.md`。
6. **Phase 4–7（下一轮迭代）**：实施方向 D（学科化深度质量引擎）、方向 E（动态专家与反证协作 V2）、方向 F（阅读器 V3 / 工单 V2 / 工作空间全面精简）、组织真实三类用户可用性研究（解除 `Pending User Study`）并完成 V8 正式发行验收。
