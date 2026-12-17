# 《论衡 LunHeng》V8.0 Next Generation — Round 2 实现报告

- **开发分支**: `feature/v8-round2`（独立工作树 `v8-worktree/`）
- **开发方式**: 严格文件所有权划分的多路并行研发 + 主控统一联调、全栈集成与实测收口
- **核心原则**: 100% 真实后端引擎、真实 SQLite WAL 持久化、真实 HTTP/CLI/Playwright 调用、零伪造数据、V7.0.0 零改动。

---

## 1. 交付模块清单与文件落点

### 方向 D：Deep Scientific Quality Engine V2
| 文件路径 | 核心实现 | 验证状态 |
|---|---|---|
| `demo/prototype/quality_rules/__init__.py` | `QualityRuleStore` (SQLite WAL)、14 字段 Schema 强校验、规则冲突检测、候选规则治理门禁（模型提案默认 `candidate` + `enabled=False`，必须通过回归且由 `reviewer='author'` 批准） | 已验证（9/9 单测 + HTTP 集成） |
| `demo/prototype/quality_rules/biomedical.py` | 生物医学与生命科学规则包（8 条版本化规则 + 内置自测） | 0 冲突，自测全过 |
| `demo/prototype/quality_rules/clinical.py` | 临床医学与公共卫生规则包（8 条规则，CONSORT/STROBE/PRISMA，观察性研究自动豁免 RCT 随机化） | 0 冲突，自测全过 |
| `demo/prototype/quality_rules/engineering_cs.py` | 工程与计算机科学规则包（8 条规则，数据泄露/消融/多随机种子/复现环境） | 0 冲突，自测全过 |
| `demo/prototype/quality_rules/physical_chem_materials.py` | 物理、化学与材料科学规则包（7 条规则，表征条件/仪器标定/误差传播/安全声明） | 0 冲突，自测全过 |
| `demo/prototype/quality_rules/social_psych.py` | 社会科学与心理学规则包（7 条规则，心理测量信效度/伦理/多重比较/外推边界） | 0 冲突，自测全过 |
| `demo/prototype/scientific_quality_v2.py` | 学科与研究类型识别、11 项研究设计审查、12 项统计审查（严格 A/B/C 认识论类别）、6 级主张强度分析、10 维质量独立评估、增量定向复核 `recheck_scientific_quality_v2`、Markdown 报告与 20 例基准运行器 | 20/20 基准 PASS，9/9 单测 PASS |

### 方向 E：Dynamic Expert Collaboration V2
| 文件路径 | 核心实现 | 验证状态 |
|---|---|---|
| `demo/prototype/expert_collaboration_v2.py` | 7 类正式科研专家契约、`DynamicExpertRouter`（Kahn 算法 DAG 无环校验、单专家/并行/串行依赖/条件升级、预算约束、显式 `not_executed`）、`ExpertCollaborationOrchestrator`（WAL 暂停/恢复、幂等键、故障重试降级）、5 阶段 `IndependentCounterReviewEngine`、强制反伪独立性审计 (`独立性未充分确认`)、13 字段逐字证据校验器、非多数投票冲突裁决器、诚实预算与真实模型状态遥测 | 16/16 基准 PASS，14/14 单测 PASS |

### 方向 F 与第 10 节科研创新模块
| 文件路径 | 核心实现 | 验证状态 |
|---|---|---|
| `demo/prototype/ticket_workflow_v2.py` | 严格 11 态工单生命周期状态机、模型永不可关闭硬门禁、仅口头回复不可关闭需证据核验工单硬门禁、安全可逆撤销（拒绝撤销已解决终态）、去重/聚类/依赖图、SQLite 触发器保护 SHA-256 审计链、原生兼容 Quality V2 + Experts V2 自动建单 | 18/18 单测 + HTTP 集成 PASS |
| `demo/prototype/research_innovations_v2.py` | 10.1 项目级研究决策记忆（严格 `project_id` 隔离 + SQLite `CHECK` 禁止外部训练与跨项目共享）、10.2 科学修订影响图（7 类传播目标 + 最小必要复核计划）、10.3 投稿就绪智能（`predicts_acceptance=False`, `acceptance_probability=None`）、10.4 七要素可解释研究决策卡 | 18/18 单测 + HTTP 集成 PASS |
| `demo/prototype/web/v8_workspace_v3.js` | 全新研究工作台 V3：双栏独立滚动阅读器 V3（目录/全文搜索/跳转历史/选区浮动操作栏/在线修订 Diff/影响图/定向复核）、工单 V2 11 态处理中心、动态专家与独立反证工作区、科研质量驾驶舱 V2、自动保存与刷新后草稿恢复、统一通知中心、安全快捷键与零闪烁持久壳 | Playwright 22/22 PASS，5 视口 0 溢出 |
| `demo/prototype/web/v8_workspace_v3.css` | 现代化冷调中性色设计系统样式，严格 `>=12px` 字号底线，响应式 1440/1280/1024/768/390px 布局 | 视觉截图逐项核验通过 |
| `demo/prototype/web/v8_research_engine.js` | 同步完成持久壳防闪烁重构（修复全量 `root.innerHTML` 替换根因） | Round 1 集成回归通过 |

### 全栈接入层（HTTP / CLI / 导航）
| 文件路径 | 变更内容 |
|---|---|
| `demo/prototype/v8_api_bridge.py` | 新增 19 个 Round 2 统一接口函数（Quality V2 / Experts V2 / Tickets V2 / Workspace Innovations & 全链路 Pipeline），保持 Round 1 基准口径 `v8_independent_cases_total == 44` 完全向后兼容，独立披露 `v8_round2_cases_total == 36` |
| `demo/prototype/server.py` | 注册全部 7 个 GET 与 16 个 POST Round 2 路由；严格区分 HTTP `403`（权限/隐私硬门禁）、`404`（资源不存在）、`400`（非法流转/参数） |
| `demo/prototype/cli.py` | 新增 7 个 Round 2 子命令（`v8-quality-analyze` / `v8-quality-report` / `v8-quality-rules` / `v8-expert-route` / `v8-expert-review` / `v8-counter-review` / `v8-expert-trace`）并扩展 `v8-benchmark --suite round2\|all_v8` |
| `demo/prototype/web/index.html`, `app.js`, `navigator.js` | 注册 `workspace-v3` 侧栏与顶栏入口、`Ctrl+Shift+F` 全局检索快捷键及 5 条 V8 Round 2 命令面板快捷操作 |

---

## 2. 联调期发现并根治的真实缺陷（均已修复并入回归）

1. **跨模块 Schema 衔接缺口**: 初始联调时 `ticket_workflow_v2.create_tickets_from_quality_and_experts` 仅读取 V7 风格 `findings` 字段，未适配 V8 Quality V2 的 `rule_evaluations` / `statistics.detailed_checks` / `claims.claims` 与 Experts V2 的 `expert_outputs`。已原生兼容全部结构并经 13 步演示与 Playwright 全栈实测通过。
2. **基准接口关键字参数差异**: `v8_api_bridge.handle_v8_benchmarks_run` 调用 `run_expert_collaboration_benchmark_v2` 时误传 `write_receipt_path=None`（正确签名为 `write_receipt=False`）。已修复并通过 `v8-benchmark --suite round2` CLI 与 HTTP 双验证。
3. **按钮点击闪烁根因修复**: 定位并根除 `v8_research_engine.js` 点击时重写整个根容器 `root.innerHTML` 导致的重排闪烁；在 `v8_workspace_v3.js` 采用持久壳 + 局部插槽 + 单一事件委托架构，经 Playwright 断言点击后 `.v8w-shell` DOM 节点引用恒等。
4. **390px 移动端标签栏视觉折行**: 视觉检查 `06_responsive_mobile_390.png` 发现窄屏下 `.v8w-tab-btn` 中文字符纵向折行与 `<select>` 宽度过长；已补齐 `white-space: nowrap; flex-shrink: 0;` 与 `.v8w-topbar-controls .v8w-select { max-width: 100%; }` 并复验截图清晰整洁。
