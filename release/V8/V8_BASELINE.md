# 《论衡 LunHeng》V8.0 Next Generation 研发基线与全仓审计（V8_BASELINE）

- **审计时间**：`2026-12-17 10:46 CST`（`2026-12-17T02:46Z`）
- **V7.0.0 不可变基线**：
  - 公开仓与标签：`https://github.com/abzzyyxcpht/LunHeng` · Tag **`v7.0.0`** · Commit **`76a39cdc6a256dafab8b361a3153d16f57945e76`**
  - 源码树指纹：`82e545cb194a70974a0b943d2fde94e59ab2b727a25898142e80e755aae8f9b9`
  - 不可变保护验证：`release/V7/SHA256SUMS.txt` 保持 **360/360 PASS**、`决赛交付/DEMO-不爱吃冻梨队-论衡.zip` 与三套 Windows 7.0.0 发行物原封未动、`demo/.local/*.sqlite3` 用户数据库与 DPAPI 凭据零改动。
- **V8 隔离开发环境**：
  - 独立 Git Worktree：`e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\v8-worktree`
  - 独立分支：**`feature/v8-next-generation`**（基于 `v7.0.0` 切出，`git rev-parse HEAD = 76a39cdc6a256dafab8b361a3153d16f57945e76`）
  - 宿主机共享虚拟环境：`demo\.venv\Scripts\python.exe`（Python `3.13.9`）与 `.workswarm-venv`（只读复用，绝不污染 V7 源码树）。

---

## 一、全仓库现有模块与技术债审计矩阵

经 `demo/prototype/`（106 个 `.py` 模块）与 `demo/prototype/web/`（15 个 V5–V7 前端资产）逐项审计：

| 现有子系统 | 核心源码与规模 | V7 成熟状态 | 实测短板与技术债（V8 演化切入点） | V8 复用与演进策略 |
| --- | --- | --- | --- | --- |
| **多模态科研图表** | `multimodal_figure_engine.py` (4,713 行) | 12 例冻结集 12/12，均误差 0.193%，SVG/PDF/光栅支持 | ① 图表分类集中于基础柱/折/散点/热力/多子图，缺箱线图、森林图、Kaplan-Meier 生存曲线与双纵轴结构语义；② 数值恢复未按 5 级来源（PDF 矢量/结构化/OCR/像素反推/模型推断）细化置信区间；③ 缺 Figure→Claim→Results→Methods→Conclusion 五段跨模态联合推理；④ 无 Pillow/numpy 便携环境对光栅 PNG/JPEG 仅做头尺寸探测。 | **复用 V7 安全守卫与提取器**，在 `multimodal_figure_v2.py` 扩展 11 类图表结构识别、5 级数值溯源、五段联合推理与纯标准库 PNG/JPEG 轻量分析器。 |
| **跨论文全文证据** | `cross_paper_evidence.py` (3,876 行) + `connector_probe.py` (645 行) | 12 例冻结集 12/12，5 级许可/支持、条件泛化、同团队去重 | ① 缺乏可插拔统一开放科研数据适配层（OpenAlex/Crossref/PMC OA/arXiv 统一模型、限速/重试/断点缓存）；② 独立性判断偏重作者/数据集关键词重叠，缺少多信号融合及“独立性未确认”显式输出；③ 冲突归因尚未细分 6 类（真正冲突 vs 条件/群体/方法/统计口径差异 vs 无法判断）；④ 缺少 8 层实体（Paper→Claim→Method→Dataset→Result→Figure→Citation→Evidence）交互式网络。 | **复用抗 SSRF 规则与 V7 引文验证**，新增 `open_research_provenance.py`、`open_research_adapter.py` 与 `cross_paper_network_v2.py`。 |
| **证据智能与图谱** | `evidence_engine.py` (2,744 行) + `consistency_network.py` (1,905 行) | 5 桶证据、12 类节点图谱、8 类跨版本失效 | 存在 `evidence_chain.py` / `consistency_network.py` / `evidence_engine.py` 三层历史渐进叠加；大型图谱一次性渲染数百节点存在前端 DOM 压力。 | V8 不推倒重写 V7 引擎，由 `cross_paper_network_v2.py` 输出分页/渐进式加载图谱载荷，并在前端实现按需展开与聚焦路径。 |
| **深层质量审查** | `deep_quality_engine.py` (2,823 行) + `submission_readiness.py` (1,450 行) | 6 类结论强度、4 级统计边界、8 维复现、12 维就绪 | 缺按学科（生物医学/计算机/工程/社科/自然科学）版本化规则配置及研究设计前后一致性（问题↔假设↔纳排标准↔方法）深查。 | 纳入 Phase 4（Direction D），复用 `deep_quality_engine.py` 扩展学科规则包。 |
| **自主 Agent 与蜂群** | `agent_orchestrator_v6.py` (2,693 行) + `tool_registry.py` (1,217 行) + `v7_planner_tools.py` (1,192 行) | 16 声明式工具，15/15 修复，WAL 恢复 5/5，HITL 审批 | `task_planner.py`（V5）与 `agent_orchestrator_v6.py`（V6/V7）并存；专家角色尚未按问题类型动态路由，缺少强制证据驱动协议与高风险独立反证闭环。 | 保留 V5/V6/V7 兼容性，Phase 5 升级动态专家路由与反证交叉审查。 |
| **评测与安全合规** | `v6_benchmark_suite.py` (2,797 行) + `v7_model_eval.py` (1,665 行) + `v7_security_compliance.py` (2,081 行) | 39 例冻结集（15+12+12）全绿，18/18 安全不变量，诚实 6 态在线状态 | 缺少独立于 39 例冻结集的**真实开放科研数据 Benchmark**；MiniMax 本机 DPAPI 密钥仍为 `HTTP 402` 余额不足（外部阻塞）。 | 新增独立 V8 开放科研数据 Benchmark、多模态 V2 基准与跨论文网络 V2 基准，分任务统计绝不合并掩盖弱项。 |
| **Web 与桌面 UI** | `index.html` + `v5_*.js` + `v6_*.js` + `v7_*.js` | 现代冷灰中性色，5 视口零溢出，WebView2 防闪烁 | V5/V6/V7 多期增量面板存在入口分散、重复摘要卡偏多问题。 | V8 第一轮先接入真实后端驱动的 V8 开放证据/多模态 V2/跨论文网络交互工作台，Phase 6 统筹工作空间精简与阅读器 V3。 |

---

## 二、2026-12-17 合法开放科研接口实时连通性探活

在启动方向 A 前对四大公开科研数据接口执行了只读单次探活（遵守礼貌 `User-Agent`、超时 12s、零绕过限制）：

| 开放科研数据源 | 探活接口 | 2026-12-17 实测状态 | 许可与访问策略 |
| --- | --- | :---: | --- |
| **Crossref REST API** | `https://api.crossref.org/works/10.18653/v1/2021.naacl-main.365` | **`HTTP 200 OK`** | 公共元数据（CC0 事实元数据），支持 Polite Pool `User-Agent` |
| **arXiv Atom API** | `https://export.arxiv.org/api/query?id_list=2105.03011` | **`HTTP 200 OK`** | 开放元数据/摘要与论文显式声明许可（如 CC BY 4.0 / arXiv 非独占许可） |
| **PubMed Central (NCBI E-utilities)** | `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pmc&id=PMC7118600&retmode=json` | **`HTTP 200 OK`** | 公共元数据 + PMC Open Access Subset 开放许可全文 XML（需核验每篇 `<license>` 字段） |
| **OpenAlex REST API** | `https://api.openalex.org/works/...` | **`Timeout`（TLS 握手超时 12s）** | CC0 开放元数据；适配器须完整实现重试/超时优雅降级并诚实记录 `network_timeout`，绝不伪造成功 |

---

## 三、V7.0.0 回归基线保护约定

- V8 第一轮交付结束前，必须在 `v8-worktree` 上运行 V8 全部新增单元测试/集成测试/专项 Benchmark，**并回归验证 V7 核心测试集 0 退化**。
- 宿主机 `release/V7/SHA256SUMS.txt` 须再次复核保持 **360/360 PASS**，证明 V7 封版零污染。
