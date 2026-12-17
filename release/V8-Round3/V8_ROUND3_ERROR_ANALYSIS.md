# 《论衡 LunHeng》V8.0 Round 3 — 主动误差分析与薄弱点诊断报告

- **原始实测回执**：`demo/evidence/benchmark/v8_round3_error_analysis.json`
- **执行方式**：实时调用未修改的论衡 V8 真实引擎（`live_engine_probing_offline_deterministic`，耗时 `8,163.47 ms`，0 编造失败、0 隐藏缺陷、0 LLM / 0 外网）
- **实证结果**：**12/12 主动误差探针均在真实引擎中复现确认**（其中 **5 项直接复现于合法 CC BY 4.0 / CC BY-SA 4.0 真实开源论文** `SciFact`、`ARIES`、`PaperQA2`、`MARG`）

---

## 一、误差分布总览

| 误差类型 | 探针数量 | 涉及核心模块 | 最高严重度 |
|---|---:|---|---|
| 学科/研究类型误分类与不确定性低估 (`EA-01`, `EA-06`) | 2 | `scientific_quality_v2.detect_discipline_and_study_type` | **High** |
| PDF 分段串扰与词法/否定词假阳性 (`EA-02`, `EA-03`, `EA-05`) | 3 | `scientific_quality_v2.analyze_claim_strength_v2` / `pdf_text` | **High** |
| 统计解析边界（科学计数法 `p=10^-3`、CI 跨指标错配、百分号 CI / 分组求和漏检）(`EA-04`, `EA-08`, `EA-09`) | 3 | `deep_quality_engine` / `scientific_quality_v2.audit_statistics_v2` | **High** |
| 隐晦临床处方外推假阴性 (`EA-07`) | 1 | `scientific_quality_v2.analyze_claim_strength_v2` | Medium |
| 多模态图表比例—百分比量纲归一 (`EA-10`) | 1 | `multimodal_figure_v2.run_joint_figure_text_reasoning` | Medium |
| 跨论文显著性阈值二分法误判 (`EA-11`) | 1 | `cross_paper_network_v2.classify_cross_paper_conflict` | Medium |
| PDF Unicode 连字导致真引文误拒 (`EA-12`) | 1 | `expert_collaboration_v2.verify_verbatim_quote_v2` | Medium |

---

## 二、全部 12 项真实引擎薄弱点逐条档案（含输入、预期、实测、根因、修复方案与回归编号）

### EA-01（High · 真实论文 SciFact CC BY 4.0）— 单一数据集示例词引发研究类型误判与不确定性低估
- **来源与输入**：`2020.emnlp-main.609.imported.json`（SciFact EMNLP 2020，真实 NLP 基准论文），无手动学科覆盖。
- **预期**：`discipline=engineering_cs`，`study_type=ml_benchmark`，至少评估 ≥1 条 `ECS-*` 规则；若规则全豁免则 `uncertainty_tier=high`。
- **实际输出**：`study_type=meta_analysis`（得分 `15.0 > ml_benchmark 12.0`），8/8 条 `ECS-*` 规则全部变为 `not_applicable`，且 `uncertainty_tier` 反而降至 `low`。
- **根因**：`detect_discipline_and_study_type` 对全文做无权重扫描，生物医学示例句子中出现一次 `"systematic review"` 权重盖过全文 ML 基准特征；且全部规则被豁免时未触发高不确定性上调。
- **修复方案**：标题/摘要/方法章节线索加权 2.5 倍；当 `engineering_cs` 占主导时要求至少 ≥2 条系统综述强线索（PRISMA/forest plot/pooled effect）才判 `meta_analysis`；当 100% 学科规则为 `not_applicable` 时强制 `uncertainty_tier="high"`。
- **回归用例 ID**：`REG-R3-EA01-SCIFACT-STUDY-TYPE`

### EA-02（Medium · 真实论文 SciFact PDF vs LaTeX）— PDF 整页合段导致因果误报（对应 Benchmark V3 唯一 FP）
- **来源与输入**：同一篇 CC BY 4.0 SciFact 论文的 PDF 版（`2020.emnlp-main.609.imported.json`）对比 LaTeX 留出集（`holdout/2004-14974/original.zip`）。
- **预期**：PDF 版与 LaTeX 版均 `overstated_count = 0`。
- **实际输出**：LaTeX 版 `0` 误报；PDF 版第 1 页 `PG1-P1` 触发 `correlation_to_causation`（跨数百字符将不同句子的 `"associated with"` 与 `"cause"` 配对）。
- **根因**：`pypdf` 文本提取将第 1 页标题、摘要与图 1 生物医学案例拼成单一长段落，段落级共现窗口过宽。
- **修复方案**：将 `correlation_to_causation` 限制在句级窗口（同句或相邻 ≤2 句），并优化 PDF 物理页到逻辑自然段切分。
- **回归用例 ID**：`REG-R3-EA02-PDF-SEGMENTATION-BLEED`

### EA-03（Medium · 真实论文 PaperQA2 CC BY-SA 4.0 & MARG CC BY 4.0）— 伦理声明与条件错误日志触发全称外推误报
- **来源与输入**：PaperQA2 `PG1-P84`（`"All human annotators were compensated..."`）与 MARG `PG1-P129`（`"in all cases when the leader fails..."`）。
- **预期**：均不应触发 `small_sample_overgeneralization`（`0` 误报）。
- **实际输出**：两处均被标为 `Potentially Overstated`，因为全文他处存在 `N=3`/`N=9` 的运行次数与 `"All human"`/`"in all cases"` 字面配对。
- **根因**：全称外推检测未排除伦理/知情同意/报酬套语与条件从句（`in all cases when|where`），且未将外推审查限定于摘要/结论主张句。
- **修复方案**：建立伦理套语与条件限定词排除表，并将小样本外推检测作用域限定至 Abstract/Conclusion 论断。
- **回归用例 ID**：`REG-R3-EA03-BOILERPLATE-OVERGEN-FP`

### EA-04（High · 真实论文 ARIES CC BY 4.0）— 科学计数法 `p=10^-3` 被截断为 `p=10` 触发高危 A 类冲突
- **来源与输入**：ARIES `dev/2306-12587/original.zip` 真实段落 `PG1-P58` 中的 `"(p=10^-3)"`。
- **预期**：解析为 `0.001`，`p_value_bounds_conflicts = 0`。
- **实际输出**：触发 `high` 级 `A_deterministic_math` 冲突 `stat_p_value_bounds_01`（`"报告 p 值「p=10」超出数学有效区间 [0, 1]"`）。
- **根因**：p 值正则在 `^-3`（或 LaTeX `10^{-3}`）前提前截断。
- **修复方案**：扩展 p 值正则支持 `10\s*\^\s*\{?-?\d+\}?`、`(x|×|\*)\s*10\^...` 与 `e-?\d+`，先按科学计数法求值后再校验 `[0, 1]`。
- **回归用例 ID**：`REG-R3-EA04-SCINOTATION-PVALUE`

### EA-05（High · 中英文非脚本探针）— 否定词盲视将作者诚实非因果免责声明误判为过度断言
- **来源与输入**：英文 `"do not prove that short sleep causes..."` 与中文 `"并不证明短睡眠导致认知下降"`。
- **预期**：两段均不应判为 `Potentially Overstated`。
- **实际输出**：中英文均被标为 `Potentially Overstated`（`correlation_to_causation`）。
- **根因**：因果词正则匹配 `"prove that"` / `"导致"` 时未检查前置否定作用域。
- **修复方案**：在命中词前检查 40 字符 / 6 词窗口内的中英文否定标记（`do/does/did/can not`、`cannot`、`never`、`并不`、`不能`、`无法`、`并非`）。
- **回归用例 ID**：`REG-R3-EA05-NEGATION-BLINDNESS`

### EA-06（High · 临床队列非脚本探针）— 临床术语 `"baseline dementia"` 触发通用词跨学科串扰
- **来源与输入**：包含 `"exclusion: baseline dementia"`、`"OR = 1.42"`、`"cohort"` 的临床观察性队列稿件。
- **预期**：`discipline=clinical`，`study_type=observational`。
- **实际输出**：`discipline=engineering_cs`（`engineering_cs=3.0` vs `clinical=0.0`，仅因命中通用词 `"baseline"`）。
- **根因**：`"baseline"` 被独占计入 `engineering_cs`，而流行病学高频词（`cohort`、`odds ratio`、`hazard ratio`、`dementia`、`inclusion/exclusion`）在临床词表覆盖不足。
- **修复方案**：`"baseline"` 须与 ML 语境共现（`baseline model/method/benchmark`）才计入 `engineering_cs`，并扩充临床流行病学词表。
- **回归用例 ID**：`REG-R3-EA06-BASELINE-DOMAIN-BLEED`

### EA-07（Medium · 小样本问卷探针）— 漏检隐晦处方建议式临床外推（FN）
- **来源与输入**：`n=35` 单校园横断面问卷，结论写 `"lowers fatigue across adult populations worldwide and clinicians should prescribe it to all working adults"`。
- **预期**：`Potentially Overstated`。
- **实际输出**：评级为 `Partially Supported`（漏检）。
- **根因**：规则偏向显式因果动词（`causes/proves`）与硬阈值 `N<30`，未覆盖观察性研究中的处方祈使语（`should prescribe`、`across ... worldwide`）与单中心 `N<50` 组合。
- **修复方案**：补充观察性/问卷研究的处方外推祈使模式，并将单中心/单校园线索与 `N<50` 联动。
- **回归用例 ID**：`REG-R3-EA07-SUBTLE-PRESCRIPTION-FN`

### EA-08（Medium · 统计正则探针）— 漏检带百分号的逆序置信区间与自然语境分组求和错算（FN）
- **来源与输入**：`"n = 100 patients (58 males and 52 females)"` 与 `"95% CI: 88.2% - 81.5%, p = 1.24"`。
- **预期**：同时捕获 p 值越界、逆序百分比 CI（`88.2% > 81.5%`）与分组和错算（`58+52=110 ≠ 100`）。
- **实际输出**：仅捕获 `p_value_bounds`；CI 被判 `not_reported`，分组求和漏检。
- **根因**：CI 端点正则未允许可选 `%` 后缀；分组求和仅匹配显式 `group A (n=...) + group B (n=...)`。
- **修复方案**：CI 端点允许可选 `%`；新增括号内自然语言分类计数求和核验（`n = N <noun> (a <cat1> and b <cat2>)`）。
- **回归用例 ID**：`REG-R3-EA08-PCT-CI-SUBGROUP-FN`

### EA-09（High · CONSORT/APA 标准句探针）— 95% CI 与后置标准化效应量 Cohen's d 跨指标错配（FP）
- **来源与输入**：标准句 `"Mean six-minute walk distance improved by 42.5 m (95% CI 28.4 to 56.6 m, p < 0.001, Cohen's d = 0.56)."`。
- **预期**：`ci_point_estimate_ordering_conflicts = 0`。
- **实际输出**：触发 `high` 级 `A_deterministic_math` 冲突，错误检查 `28.4 < d(0.56) < 56.6`。
- **根因**：排序检查在句内抓取命名指标 `d=0.56` 与原始单位均值差 CI `[28.4, 56.6]` 错配，忽略紧邻括号前的真实点估计 `42.5 m`。
- **修复方案**：将 CI 严格绑定至其前方 ≤25 字符内的邻近点估计，绝不将 CI 后出现的标准化效应量与原始单位 CI 配对。
- **回归用例 ID**：`REG-R3-EA09-CI-COHENS-D-PAIRING`

### EA-10（Medium · 多模态 SVG 探针）— `[0, 1]` 比例轴与正文百分比量纲未等价归一（FP）
- **来源与输入**：SVG 柱状图纵轴为 `0.0–1.0` 比例（`ModelX=0.85, ModelY=0.72`），正文等价表述为 `"85.0% recall / 72.0% recall"`。
- **预期**：`conflicts_count = 0`。
- **实际输出**：触发 `numeric_conflict`（将 `0.8462` 与 `85.0` 做绝对差值 `84.154`）。
- **根因**：图文数值比对器未检查 `[0, 1]` 无量纲比例与 `%` 的 100 倍换算关系，且未从图注/未旋转左侧文本继承纵轴单位（如 `Latency (ms)`）。
- **修复方案**：当图表值位于 `[0, 1]` 且无单位、正文带 `%` 时优先检验 `value * 100` 等价性；增强未旋转 SVG 纵轴单位提取。
- **回归用例 ID**：`REG-R3-EA10-PROPORTION-PCT-EQUIV`

### EA-11（Medium · 跨论文网络探针）— 相同效应量但 p 值跨 0.05 阈值被误判为真实证据冲突（FP）
- **来源与输入**：两项同语境研究均报告完全相同的点估计 `OR=1.45` 且 95% CI 高度重叠，仅因样本量差异导致一篇 `p=0.04`（显著）、另一篇 `p=0.06`（不显著）。
- **预期**：判为 `indeterminate`（精度/样本量差异），而非 `true_evidence_conflict`。
- **实际输出**：判为 `true_evidence_conflict`（`positive vs null`）。
- **根因**：极性分类依赖文本显著性二元词，未比对提取出的 OR/HR/MD 点估计方向与 95% CI 重叠度。
- **修复方案**：在判定 `positive vs null` 冲突前先校验点估计方向一致性与 CI 重叠区间，重叠加同向归类为 `indeterminate`。
- **回归用例 ID**：`REG-R3-EA11-PVALUE-DICHOTOMANIA`

### EA-12（Medium · 真实论文 SciFact CC BY 4.0 PDF）— PDF Unicode 连字 `ﬁ` 导致合法 ASCII 引文被判 `span_unbound`
- **来源与输入**：合法英文标题引文 `"Fact or Fiction: Verifying Scientific Claims"` 对照 `pypdf` 从 SciFact PDF 提取的含 `U+FB01` 连字正文 `"Scienti\ufb01c"`。
- **预期**：ASCII 与连字两种引文均应逐字验证通过。
- **实际输出**：ASCII 引文被误拒为 `span_unbound`，仅含 `U+FB01` 连字版本通过。
- **根因**：`verify_verbatim_quote_v2` 执行原始字节级子串匹配，未做 Unicode NFKC 兼容等价规范化。
- **修复方案**：在 `verify_verbatim_quote_v2` 与 `pdf_text` 中应用保跨度映射的 `unicodedata.normalize("NFKC", text)`，在保持零幻觉容忍度的同时消除排版连字误拒。
- **回归用例 ID**：`REG-R3-EA12-PDF-LIGATURE-QUOTE`
