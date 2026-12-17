# 《论衡 LunHeng》V8.0 Next Generation 研发进度日志（V8_PROGRESS）

- **当前分支**：`feature/v8-next-generation`（隔离 Git worktree：`v8-worktree/`）
- **基线来源**：V7.0.0 正式标签 `v7.0.0`（Commit `76a39cdc6a256dafab8b361a3153d16f57945e76`）
- **V7.0.0 保护状态**：100% 不可变保护（`v7.0.0` 标签、`release/V7/` 360/360 SHA-256、大赛提交包 `DEMO-不爱吃冻梨队-论衡.zip`、Windows 7.0.0 三发行物与全部 V7 SQLite 数据库零修改）
- **当前阶段**：**V8 Round 1 开发、全栈集成、自动化验收与视觉核验完成**

---

## 一、Phase 0 + Round 1 完成清单（均有真实代码与测试证据）

| 阶段 / 方向 | 核心交付物 | 真实实现与验证状态 |
| --- | --- | --- |
| **Phase 0：隔离与治理基线** | `v8-worktree/`（`feature/v8-next-generation`）；`release/V8/{V8_BASELINE,V8_ROADMAP,V8_ARCHITECTURE,V8_BENCHMARK_PLAN,V8_SECURITY_PLAN}.md`；`operations/user-study-protocol.md` | **已完成**：106 模块现状审计、Mermaid 架构与依赖图、六方向优先级路线图、7 套件基准设计、10 项安全不变量、真实用户研究方案（`Pending User Study`） |
| **方向 A：开放科研数据验证引擎** | `open_research_provenance.py`、`open_research_adapter.py`、`open_dataset_benchmark.py`、`harvest_v8_open_research_snapshot.py`、`v8_open_research_corpus.json`、`v8_open_research_cases.json`、`test_v8_open_research.py` | **已完成并通过**：5 类真实可插拔适配器（Crossref / arXiv / PMC OA / OpenAlex / LocalAuthorized）、反 SSRF 白名单 HTTPS + 禁止 3xx 跳转 + 反付费墙绕过、SQLite WAL 缓存/断点恢复/触发器保护 SHA-256 哈希链审计日志、真实联网抓取 18 条开放科研记录快照、独立 16 例 8 任务开放基准 **16/16 PASS**、单元测试 **16/16 PASS** |
| **方向 B：多模态科研图表引擎 V2** | `multimodal_figure_v2.py`、`generate_v8_multimodal_fixtures.py`、12 项科学 SVG/PNG 样例（`data/v8_figures/`）、`v8_multimodal_v2_cases.json`、`test_v8_multimodal_figure_v2.py` | **已完成并通过**：11 类科研图表结构解析、5 级数值溯源与不变量校验（0 违规）、5 段跨模态联合推理（6 类冲突 F1=1.0, FPR=0.0）、零 PIL/numpy 纯标准库 PNG 5 滤波器解析（冷启动 `18.75ms`，便携柱状图 MAE `0.179%`）、独立 14 例多模态基准 V2 **14/14 PASS**、单元测试 **9/9 PASS** |
| **方向 C：跨论文科学证据网络 V2** | `cross_paper_network_v2.py`、`v8_cross_paper_v2_cases.json`、`test_v8_cross_paper_network_v2.py` | **已完成并通过**：8 层科学实体网络 + 10 项研究语境字段 + 15 类有向边、6 类非朴素冲突归因（假报错率 `0.0%`）、7 信号证据独立性（仅同作者强制输出「独立性未确认」诚实率 `100%`、防荟萃分析重复计数、跨版本漂移检测）、渐进分页/邻域展开/BFS 最短路径查询、独立 14 例基准 **14/14 PASS**、单元测试 **19/19 PASS** |
| **Round 1 全栈接入（HTTP + CLI + Web UI）** | `v8_api_bridge.py`、`server.py`（7 条增量 `/api/v8/*` 路由）、`cli.py`（4 条 V8 子命令）、`web/v8_research_engine.{js,css}`、`index.html`、`app.js`、`test_v8_full_integration.py`、`tools/verify_v8_e2e.py` | **已完成并通过**：全栈 HTTP + CLI 集成测试 **7/7 PASS**、Playwright 真实浏览器端到端验收 **15/15 PASS**（7/7 `/api/v8/*` 路由实测命中、0 JS 错误、0 HTTP 5xx、1440px 与 390px 均 0 横向溢出，5 张界面截图人工视觉核验通过） |
| **V7 / V6 / CLI 兼容性回归** | 9 套 V7/V6/CLI 核心测试套件 + `.gitattributes`（防止 Windows Git CRLF 改变 V7 SBOM 字节哈希） | **已完成并通过**：105/105 V7/V6/CLI 核心测试全通过，零能力倒退 |

---

## 二、可验证端到端演示入口（评委与开发者一键体验）

1. **Web 工作台端到端体验**：
   ```powershell
   cd v8-worktree\demo
   ..\..\demo\.venv\Scripts\python.exe -m prototype.server --port 8765
   # 浏览器访问 http://127.0.0.1:8765 并点击左侧「V8 科研引擎」
   ```
   - 即可依次实时体验：开放科研溯源与 SSRF 403 拦截 → 多模态图表 V2 五级溯源与纯标准库便携降级 → 8 层跨论文交互图谱与「独立性未确认」防误判 → V8 独立 44 例分层基准一键重跑。
2. **CLI 命令行端到端体验**：
   ```powershell
   cd v8-worktree\demo
   ..\..\demo\.venv\Scripts\python.exe -m prototype.cli v8-open-verify 10.1038/nature14539
   ..\..\demo\.venv\Scripts\python.exe -m prototype.cli v8-figures-v2 fig_v8_portable_bar.png --portable-stdlib
   ..\..\demo\.venv\Scripts\python.exe -m prototype.cli v8-evidence-network --preset V8-CPN-14
   ..\..\demo\.venv\Scripts\python.exe -m prototype.cli v8-benchmark --suite all
   ```

---

## 三、回滚与安全隔离说明

- V8 Round 1 全部改动位于独立分支 `feature/v8-next-generation` 与独立 SQLite 数据库 `open_research_cache.sqlite3`。
- 如需瞬间回退至 V7.0.0 封版状态：
  1. 根目录 `e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\` 下的 V7.0.0 交付包、Windows 三发行物与 `release/V7/` 从未被修改，始终可直接运行。
  2. 在 `v8-worktree` 中执行 `git checkout v7.0.0` 或移除 `v8-worktree`（`git worktree remove`）即可 100% 回到 V7.0.0 提交 `76a39cdc6a256dafab8b361a3153d16f57945e76`。

---

## 四、Round 2 研发规划（下一阶段待办）

1. **方向 D（科研质量智能分析引擎）**：落地研究设计前后一致性核查、统计报告 8 要素分级、5 学科版本化规则包与独立质量 Benchmark。
2. **方向 E（Agent 协作与自主任务系统 V2）**：落地 7 类专家角色动态路由、证据驱动输出契约、高风险独立反证交叉审查与真实成本/缓存/重试统计面板。
3. **方向 F（产品体验深度重构）**：落地阅读器 V3 双栏图文同步联动、工单工作台 V2 批量/结构化修订流与主工作区信息密度重构。
4. **真实用户可用性评测**：依据 `release/V8/operations/user-study-protocol.md` 招募三类真实科研用户完成实测，解除 `Pending User Study`。
5. **在线多模型评测**：待用户配置可用在线模型密钥/余额后，按 `release/V7/ONLINE_MODEL_EVALUATION_GUIDE.md` 执行真实多厂商在线对照。
