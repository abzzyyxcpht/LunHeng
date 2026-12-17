# 《论衡 LunHeng》V8.0 Next Generation Round 1 测试与验收报告

- **报告日期**：2026-12-17
- **研发分支**：`feature/v8-next-generation`（隔离 worktree：`v8-worktree/`，基于 `v7.0.0` `76a39cdc6a256dafab8b361a3153d16f57945e76`）
- **核心原则**：100% 实测记录、零测试预期篡改、零 Mock 替代核心业务、零隐藏薄弱子任务、100% 保护已封版 V7.0.0

---

## 一、全量测试总览（V8 专项 + V7/V6/CLI 兼容回归 + Playwright E2E）

| 类别 | 测试套件 | 用例数 | PASS | FAIL | 结论 |
| --- | --- | ---: | ---: | ---: | :---: |
| **V8 方向 A** | `prototype.tests.test_v8_open_research` | 16 | 16 | 0 | **PASS** |
| **V8 方向 B** | `prototype.tests.test_v8_multimodal_figure_v2` | 9 | 9 | 0 | **PASS** |
| **V8 方向 C** | `prototype.tests.test_v8_cross_paper_network_v2` | 19 | 19 | 0 | **PASS** |
| **V8 全栈集成** | `prototype.tests.test_v8_full_integration`（7 HTTP 路由 + 4 CLI 子命令 + SSRF/路径穿越安全拦截 + V7 接口兼容） | 7 | 7 | 0 | **PASS** |
| **V8 小计** | **4 套 V8 单元与集成测试** | **51** | **51** | **0** | **100% PASS** |
| **V7 兼容回归** | `test_v7_full_integration` | 5 | 5 | 0 | **PASS** |
| **V7 兼容回归** | `test_v7_multimodal_figure_engine`（pytest） | 14 | 14 | 0 | **PASS** |
| **V7 兼容回归** | `test_v7_cross_paper_evidence` | 18 | 18 | 0 | **PASS** |
| **V7 兼容回归** | `test_v7_planner_and_model_eval`（含 15/15 核心规划器与 5/5 WAL 恢复） | 9 | 9 | 0 | **PASS** |
| **V7 兼容回归** | `test_v7_deep_quality_and_knowledge_space` | 14 | 14 | 0 | **PASS** |
| **V7 兼容回归** | `test_v7_security_compliance`（含 12 项 V7 + 6 项 V6 安全不变量与 CycloneDX SBOM 校验） | 12 | 12 | 0 | **PASS** |
| **V6 兼容回归** | `test_evidence_engine` | 9 | 9 | 0 | **PASS** |
| **V6 兼容回归** | `test_v6_agent_orchestrator` | 11 | 11 | 0 | **PASS** |
| **CLI 兼容回归** | `test_cli` | 13 | 13 | 0 | **PASS** |
| **兼容回归小计** | **9 套 V7 / V6 / CLI 核心回归套件** | **105** | **105** | **0** | **100% PASS** |
| **浏览器端到端** | `tools/verify_v8_e2e.py`（Chromium 真实驱动全 4 个 V8 子页 + 1440px/390px 响应式） | 15 | 15 | 0 | **PASS** |
| **总计** | **全部自动化测试与端到端检查项** | **171** | **171** | **0** | **100% PASS** |

> **兼容回归期间发现并修复的真实环境问题**：Windows Git worktree 检出时默认 `core.autocrlf` 将 `demo/evidence/security/sbom_v7.json` 转为 CRLF，导致 `test_materialized_v7_evidence_artifacts_are_valid` 字节 SHA-256 不一致（LF 哈希 `1fc34c08...` 与 `security_scan_v7.json` 字节一致）。未修改任何 V7 测试预期，而是新增 `.gitattributes` 锁定 `demo/evidence/security/*.json` 与 `demo/evidence/benchmark/*.json` 为 LF 并恢复 `sbom_v7.json` 原始 LF 字节，复测 `test_v7_security_compliance` 12/12 PASS。

---

## 二、V8 独立分任务基准实测结果（44 例，与 V7 39 例严格分离）

### 2.1 方向 A：开放科研数据验证基准（`v8_open_research_receipt.json`，n=16，0 次外网，0 次 LLM）

实采真实开放科研语料快照：`v8_open_research_corpus.json`（`snapshot_sha256: 075bade3f1b22390...`，共 18 条真实记录：Crossref 3 条 HTTP 200 含非开放 Nature `10.1038/nature14539`、arXiv 6 条 HTTP 200 含 SciFact `2004.14974v1`/`v6`、PMC OA 3 条 HTTP 200 CC BY 4.0 JATS 全文、OpenAlex 1 条 HTTP 200、本地授权 CC BY 4.0 5 条；SQLite WAL 哈希链审计日志 18/18 校验通过）。

| 子任务 | 通过 | Precision | Recall | F1 | FPR | 不可核验率 | 人工复核率 | 证据定位率 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `citation_reference_matching` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| `claim_evidence_support` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| `method_result_consistency` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| `figure_text_numeric_conflict` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| `cross_paper_independence` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| `insufficient_or_unverifiable` | 2 / 2 | 1.000 | 1.000 | 1.000 | `null`（FP+TN=0） | 1.000 | 1.000 | 1.000 |
| `multi_version_evolution` | 2 / 2 | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 0.500 | 1.000 |
| `incomplete_or_degraded_material` | 2 / 2 | 1.000 | 1.000 | 1.000 | `null`（FP+TN=0） | 1.000 | 1.000 | 1.000 |

- **汇总**：16/16 PASS，`min_task_f1 = 1.0`，`overall_unverifiable_rate = 0.25`，`overall_human_review_rate = 0.3125`，`overall_evidence_localization_accuracy = 1.0`。

### 2.2 方向 B：多模态科研图表 V2 基准（`v8_multimodal_v2_receipt.json`，n=14，0 次外网，0 次 LLM）

| 评测维度 | 实测结果 | 备注 |
| --- | --- | --- |
| **图表结构识别（11 类图表）** | **14 / 14（100.0%）** | 覆盖 boxplot / forest_plot / kaplan_meier_curve / dual_axis_chart / heatmap / scatter / bar / multi_panel / microscopy / low_res / XXE |
| **数值反推 MAE（按 5 级溯源分层）** | 总 MAE **0.045%**（16 点） | `pdf_embedded_vector`: `0.0%`；`structured_extractable`: `0.0%`；`ocr_extracted`: `0.0%`；`pixel_estimated`（纯标准库 PNG）：**`0.179%`** |
| **5 级溯源不变量合规** | **14 / 14（0 违规）** | `pixel_estimated`/`ocr_extracted`/`model_inferred` 恒满足 `is_raw_experimental_data=False` 且 `requires_human_review=True` |
| **5 段跨模态联合推理（6 类冲突）** | **F1 = 1.000，FPR = 0.000**（TP=6, FP=0, TN=3, FN=0） | 6/6 类冲突召回率均 1.0，每条冲突绑定原文逐字引文与段落/章节坐标 |
| **纯标准库 Portable PNG 降级** | **3 / 3（100.0%）** | 冷启动导入 **`18.75ms`**（零 PIL/numpy/pypdf 加载），PNG 5 滤波器反滤波解析均耗时 `<45ms` |
| **安全拦截与诚实拒识** | **3 / 3（100.0%）** | 恶意 XXE/Script SVG 100% 前置阻断，显微图与低分图 100% 诚实拒识 |

### 2.3 方向 C：跨论文科学证据网络 V2 基准（`v8_cross_paper_v2_receipt.json`，n=14，0 次外网，0 次 LLM）

| 评测维度 | 实测结果 | 备注 |
| --- | --- | --- |
| **6 类非朴素冲突归因准确率** | **8 / 8（100.0%）** | True Conflict Precision/Recall/F1 = `1.000` |
| **非朴素差异假报错率（False-Error Rate）** | **0.000（0%）** | 4 类语境差异分离准确率 `100.0%`，严格践行「结果不同 ≠ 研究错误」 |
| **7 信号独立性 & 诚实率** | 配对准确率 **100.0%**；「独立性未确认」诚实率 **100.0%** | **同作者误判非独立率 = 0.0%**；缺失数据溯源时诚实输出 `[min, max]` 区间 |
| **荟萃重叠防重复计数 / 跨版本漂移** | 荟萃检出 **100.0%**；版本漂移检出 **100.0%** | 有效防止 arXiv→期刊核心数值漂移与荟萃分析重复计数 |
| **8 层交互图查询通过率** | **5 / 5（100.0%）** | 8/8 实体层覆盖、渐进分页、1-hop 邻域展开、BFS 最短路径（均耗时 `<6ms`） |

---

## 三、真实浏览器 Playwright 端到端验收（`v8-playwright-e2e-receipt.json`）

- **执行耗时**：`19.27s`
- **全部 15/15 检查通过**：
  - 7/7 新增 `/api/v8/*` 路由实测命中（含 `/api/v8/open-research/fetch` 对 `http://127.0.0.1/internal` 的 HTTP 403 SSRF 拦截实测）
  - 0 JS `pageerror`、0 非预期 `console.error`、0 HTTP `5xx`
  - 桌面 `1440×900` 与移动 `390×844` 均 `scrollWidth <= innerWidth + 2`（**0 横向溢出**）
- **视觉实拍截图（已人工逐张核验）**：
  - `release/V8/validation/screenshots/01_v8_open_research.png`
  - `release/V8/validation/screenshots/02_v8_multimodal_v2.png`
  - `release/V8/validation/screenshots/03_v8_evidence_network_v2.png`
  - `release/V8/validation/screenshots/04_v8_benchmarks_stratified.png`
  - `release/V8/validation/screenshots/05_v8_mobile_390.png`
