# 《论衡 LunHeng》V8.0 Next Generation 已知限制与诚实边界声明（V8_KNOWN_LIMITATIONS）

本文档严格遵循**绝对学术与工程诚实原则**，如实披露《论衡 LunHeng》V8.0 Round 1 在数据规模、算法边界、运行环境、在线模型与用户研究五个维度的真实限制，禁止将受控小样本基准结果包装为开放世界科研准确率。

---

## 一、开放科研数据验证引擎（方向 A）的边界与限制

1. **小样本受控基准边界**：
   - `v8_open_research_cases.json` 当前包含 **16 条独立开放科研验证案例**（8 类任务 × 每类 2 条），全部锚定在 2026-12-17 实采的 18 条真实开放科研记录（Crossref / arXiv / PMC OA / OpenAlex / 本地授权 CC BY 4.0 语料）。
   - 该 16/16 通过率仅证明当前规则引擎与适配器在 8 类典型边界任务上无硬编码且行为确定，**不能外推为任意学科、任意非结构化期刊论文的通用核验准确率**。
2. **两类拒证任务缺少阴性对照（`fpr = null`）**：
   - `insufficient_or_unverifiable` 与 `incomplete_or_degraded_material` 两类任务的 2 条样本均为应拦截/转人工复核的正例（`FP + TN = 0`），因此报告中如实输出 `fpr: null`（界面显示 `— (无分母)`），绝不伪造 `0.0%`。后续扩充样本时需补充阴性对照。
3. **外部开放 API 稳定性与许可边界**：
   - 实测中 OpenAlex 在国内网络环境下偶发 TLS 握手超时（`OpenAlexAdapter` 已实测退避重试并如实记录 `fetch_status='network_timeout'`）。
   - 系统**永久禁止绕过付费墙、禁止借用登录 Cookie/机构代理、禁止跟随 HTTP 3xx 跳转**；对于非开放许可文献（如 Nature `10.1038/nature14539`），系统仅核验元数据（`access_level='metadata_only'`, `can_verify_fulltext=False`），无法自动执行全文证据验证，需由作者合法导入自有授权全文。

---

## 二、多模态科研图表引擎 V2（方向 B）的边界与限制

1. **受控样本集边界（n=14）**：
   - `v8_multimodal_v2_cases.json` 的 14 条独立样本使用团队构造的高质量可控科学 SVG/PNG 图表与多章节稿件，用于确定性验证 11 类图表结构解析、5 级数值溯源、6 类跨模态冲突与纯标准库便携降级。
   - **不能等同于对真实扫描版低质量 PDF 截图、手绘复杂叠加曲线或重叠标签热力图的识别准确率**。
2. **纯标准库 Portable PNG/JPEG 降级能力边界**：
   - `analyze_raster_portable_stdlib` 实现了零 `PIL`/`numpy` 依赖的 PNG `IHDR`/`PLTE`/`IDAT` 扫描线解码（5 种标准滤波器 `0..4`）与 JPEG `SOF0`/`SOF2` 头解析，在干净合成柱状图（`fig_v8_portable_bar.png`）上实现 `0.179%` MAE 与 `<40ms` 延迟。
   - 但纯标准库路径**不包含通用光学字符识别（OCR）引擎或视觉大模型（VLM）**；对于无 `axis_hints` 辅助的复杂光栅散点图、倾斜坐标轴、旋转文字或强背景噪声显微图，系统将诚实输出 `recognition_status='unreliable'` 并提示「图表结构无法可靠识别，需要人工检查」，绝不猜测数值或单位。
3. **像素反推误差边界**：
   - 所有 `pixel_estimated`、`ocr_extracted`、`model_inferred` 数值均带有明确估算误差区间，且强制锁定 `is_raw_experimental_data = False`、`requires_human_review = True`，严禁冒充原始实验数据。

---

## 三、跨论文科学证据网络 V2（方向 C）的边界与限制

1. **确定性规则与语义理解边界**：
   - `cross_paper_network_v2.py` 在 Round 1 采用 100% 离线确定性规则抽取研究语境（研究对象、样本人群、实验条件、研究设计、统计方法等 10 字段）与 6 类非朴素冲突归因。
   - 对于极度隐晦的跨学科隐喻表达或未显式写入摘要/结果段的隐含实验前提，规则可能将其归入 `indeterminate` 并转交人工复核，而非强行自动裁决。
2. **证据独立性上限**：
   - 当公开文献未披露数据集名称、临床试验注册号（NCT/ISRCTN）、队列名称或样本来源时，即便作者或机构相同，系统严格输出 `independence_unconfirmed`（「独立性未确认」）并给出 `[min, max]` 有效独立源区间，需要领域作者人工核对原始研究注册信息。

---

## 四、在线多模型评测与外部服务阻塞（诚实保留）

1. **MiniMax 在线余额阻塞仍未解除**：
   - 与 V7.0.0 一致，当前环境中的 `MiniMax-M3.1-Flash-Preview` 在真实联网调用时返回 `HTTP 402 insufficient_balance_error`；其余厂商模型（DeepSeek / Qwen / OpenAI / Anthropic）尚未配置本机 API 密钥。
   - 本轮严格遵守**不自动充值、不伪造在线调用、不伪造 Token 与费用、不用离线规则冒充在线模型**的红线，在线多模型评测继续如实标记为外部条件阻塞。
2. **上游开源社区 PR 与 Agentic Hub 状态**：
   - `openJiuwen-ai/agent-core#3731` 已通过 `license/cla: SUCCESS`（`@abzzyyxcpht` 签署），处于等待上游维护者评审合并状态。
   - Agentic Hub 六类 v2.0.0 生态资产包仍为 `Pending Manual Upload`（需团队成员登录官方平台手动上传）。
   - 如后续需要向 `openJiuwen-ai/jiuwenswarm` 提交新的生态贡献 PR 并涉及 CLA 协议签署，必须提前通知用户确认并签署后再操作。

---

## 五、尚未在 Round 1 完成的规划事项（明确划归 Round 2 / 外部条件）

| 类别 | 项目 | 当前真实状态 | 说明 |
| --- | --- | --- | --- |
| **用户研究** | 三类真实科研用户可用性评测（在读研究生 / 一线作者 / 审稿人） | **`Pending User Study`** | 已建立完整协议 `release/V8/operations/user-study-protocol.md`，严禁伪造用户反馈，待真实招募测试后补录 |
| **方向 D** | 学科化科研质量智能分析引擎（5 学科版本化规则包 + 研究设计前后一致深度审核） | **Planned for Round 2** | 现有 V7 `deep_quality_engine.py` 持续稳定运行，V8 学科规则包将在 Round 2 增量交付 |
| **方向 E** | Agent 协作与自主任务系统 V2（7 类专家动态路由 + 高风险独立反证交叉审查） | **Planned for Round 2** | 现有 V7 16 工具规划器（15/15）与 WorkSwarm 保持 100% 可用 |
| **方向 F** | 阅读器 V3 双栏图文同步 + 工单工作台 V2 全面精简重构 | **Round 1 已交付 V8 独立引擎交互页；深度重构在 Round 2** | Round 1 已在 `#research-v8-tab` 提供真实后端驱动的 4 大交互工作区（0 空壳、桌面/移动 0 溢出） |
| **桌面发行物** | V8 独立 Windows Portable / ZIP / NSIS 打包 | **暂未构建（刻意保留 V7.0.0 正式版不被覆盖）** | 严格保护已封版并提交比赛的 V7.0.0 Windows 三发行物与大赛 ZIP |
