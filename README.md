# DEMO-不爱吃冻梨队-论衡

## 一、项目公开源码仓库

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng（Apache-2.0，已同步最新 **Flagship V7 Final Release (`v7.0.0`)** 完整源码：多模态科研图表智能核验引擎、跨论文全文证据验证引擎、16 工具声明式注册与 15/15 修复自主动态重规划 Agent、深层科研质量审查与项目级科研知识空间、39 案例三大冻结科研 Benchmark 与 6 态诚实在线模型评测框架、18/18（V6+V7）本地安全不变量自检与 179 依赖 CycloneDX 1.5 SBOM、三大统一构建 Windows 7.0.0 发行物（便携版 / 免安装 ZIP / NSIS 安装程序），以及经独立洁净沙箱验真的 **6 类全满贯 v2.0.0 Agentic Hub 跨领域资产**）。

## 二、项目简介

**论衡（LunHeng）** 是面向科研作者的 **AI 原生科研完整性核查、多模态与跨文献证据调查、论文修订与投稿准备工作台（AI-native Scientific Research Integrity & Submission Readiness Workspace）**。

- **轨道 A（确定性事实、多模态与跨文献证据内核）**：对导入的 Word、单/多文件 LaTeX ZIP、Markdown、文字 PDF、科研图表（PNG/JPEG/SVG/PDF 嵌入图）与逐行实验 CSV 执行可复算核查；将每条主张拆解为 5 类显式证据桶（Direct / Indirect / Contradictory / Missing / Unverified）与 7 要素可解释可信度核验（缺证直标“证据不足，暂不能确认”）；在 V7 进一步扩展**多模态图表结构/误差带估算与正文一致性核查**（严格区分原始数据与图像估算，无法可靠识别时强制要求人工检查）、**跨论文全文 5 级许可与 5 级引文支持核验**（识别条件泛化与非独立来源去重）、**深层科研质量审查**（不代作者自动改写）及 **项目级科研知识空间**（硬性 403 作者独占 `confirmed_fact` 写入门禁）；规则工单状态严格由确定性复核决定，任何模型均无越权关闭入口。
- **轨道 B（openJiuwen 自主动态重规划 Agent 与双轨协同蜂群）**：基于原生 `openjiuwen`（`ReActAgentEvolve` + `VerbatimEvidenceRail` + `ContextEngineConfig` + `LLMCallOperator`）、`WorkSwarm`（`SwarmFlow`）与 V7 **16 工具声明式能力注册中心**，完成运行中动态重规划、HITL 敏感动作人工审批、硬预算熔断、故障 0 重复恢复、4 角色盲审、一票否决反事实证明与 4 项 A/B 回归门禁护航自演进。

## 三、核心创新与产品亮点（Flagship V7）

1. **多模态科研图表智能引擎（Multimodal Scientific Figure Intelligence · V7 突破一）**：
   - 支持从 PDF、DOCX、LaTeX ZIP 归档（含 QASPER 实稿 `qasper_learning_curve.png` / `qasper-fig1.pdf`）及独立 PNG/JPEG/TIFF/SVG 提取并解析柱状图、折线图、散点图、多子图与误差棒，输出结构、单位、图例、数据系列与估算误差范围，并接入统一多模态证据图谱。
   - **严格诚实边界**：明确区分原始实验数值与图像像素估算值；遇到低分辨率、显微图像或不可靠曲线时强制输出 **“图表结构无法可靠识别，需要人工检查。”**；拦截含 `<script>`/`javascript:`/`<!ENTITY>` XXE 的恶意 SVG。
   - **12 案例多模态冻结 Benchmark**（`demo/evidence/benchmark/v7_multimodal_receipt.json`）：**12/12 PASS**，结构识别准确率 `100%`，平均数值误差 `0.193%`，诚实人工复核标注率 `50%`，0 误报。
2. **跨论文全文证据验证引擎（Cross-Paper Evidence Intelligence · V7 突破二）**：
   - 严格区分 **5 级访问权限**（`metadata_only` / `abstract_only` / `open_fulltext` / `user_authorized_fulltext` / `restricted_paywalled`）与 **5 级支持判定**（`directly_supported` / `partially_supported` / `contextually_supported` / `contradicted` / `unverifiable`）；无全文或付费墙文献绝不伪装完成全文核查。
   - 实现研究条件/适用范围匹配（检出泛化扩大并提示 *“原文证据仅支持特定研究条件，当前表述可能存在适用范围扩大。”*）、多篇文献正反分歧完整保留、同团队/同数据集伪独立来源去重，以及抗 SSRF 域名白名单 + SQLite WAL SHA-256 缓存 + Prompt Injection 隔离。
   - **12 案例跨论文冻结 Benchmark**（`demo/evidence/benchmark/v7_cross_paper_receipt.json`）：**12/12 PASS**，`F1 = 1.0000`，引文支持判定准确率 `100%`，非独立去重准确率 `100%`，不可核验诚实率 `100%`，0 外部网络调用。
3. **16 工具自主动态重规划 Agent 泛化修复与诚实多模型评测框架（V7 突破三）**：
   - 根因修复 V6 编排器在无证主张（`BENCH-10`）、跨版本失效（`BENCH-12`）与审稿回复错配（`BENCH-13`）上的工具/上下文缺口（新增通用工具 `claim_strength_audit`、`rebuttal_verification`、`multimodal_figure_audit`、`cross_paper_verification`，0 案例 ID 硬编码，通过独立未见论文泛化回归）。
   - **15 案例核心冻结集 3 轮重复实测**（`demo/evidence/benchmark/v7_multi_model_eval.json`）：`v7_agent_planner` 由 V6 的 12/15（F1 86.96%）提升至 **15/15 PASS（F1 100.00%、FPR 0.00%、幻觉率 0.00%、WAL 0 重复恢复 5/5 = 100%）**；同步声明小样本冻结集不可外推为通用同行评审准确率。
   - **6 态诚实在线模型评测与默认隐私外传门禁**：明确划分 `completed` / `failed` / `blocked_insufficient_balance` / `unconfigured_needs_api_key` / `skipped_by_privacy_policy` / `not_run`；默认 `allow_external_transmission=False` 拦截未授权稿件外发。本机实测 DPAPI MiniMax 端点返回真实 **`HTTP 402 insufficient_balance_error`**，系统准确归类为 `blocked_insufficient_balance` 且绝不伪造分数、Token 或费用。
4. **深层科研质量审查与项目级科研知识空间（V7 突破四）**：
   - `deep_quality_engine.py` 识别 6 类结论强度与因果外推风险（`auto_rewrite_applied=False`，绝不代作者改写）、区分可确定性复算的 SE/CI/p 值与仅可做一致性检查的统计项、生成 8 维可复现性缺口与 9 项交付结构检查。
   - `project_knowledge_space.py` 在 SQLite WAL 中建立严格 `project_id` 隔离的项目知识空间与记忆库，支持跨稿件 4 类差异识别，并实施 **硬性 `403 Forbidden` 作者独占门禁**——模型/Agent 严禁直接写入 `confirmed_fact`。
5. **现代极简多模态 UI、防闪烁桌面内置工作室与统一 Windows 7.0.0 发行（V7 工程封版）**：
   - 延续 V5/V6 冷调中性色现代极简系统（0 泛黄旧纸、0 Emoji 装饰、0 廉价渐变、功能字号 ≥12px、保留原 Logo），新增 V7 多模态图表与跨论文抽屉、深层质量与项目知识空间面板、4 标签纯 SVG Benchmark/安全仪表盘；通过多视口零溢出验收与三套端到端科研闭环实测。
   - 修复 `ecosystem_telemetry.py` 首启冷加载 `openjiuwen` 耗时 >30s 的性能瓶颈（延迟导入降至 <1s）及 `ecosystem/` 随包分发缺口；同一 V7.0.0 源码树统一生成带一致 `release-manifest.json` 的便携版、免安装 ZIP 与 NSIS 安装程序，全量通过中文含空格洁净路径安装、重启持久化、静默卸载与用户数据保留验收。
6. **18/18 安全合规、179 依赖 SBOM 与 openJiuwen 7 项核心能力 + 6/6 v2.0.0 Hub 资产**：
   - 深度集成 openJiuwen 7 项核心能力与 WorkSwarm 一票否决蜂群；通过 **18/18（V6 6 项 + V7 12 项）安全不变量自检**与 0 密钥泄露扫描；产出 CycloneDX 1.5 SBOM（开发主环境 179 组件 + 便携运行时清单）；6 类 Agentic Hub 资产统一升级 `v2.0.0` 并经独立洁净沙箱 6/6 PASS（0 密钥）。

## 四、提交包目录结构与材料清单

| 路径 | 内容说明 | 状态 |
| --- | --- | --- |
| `README.md` | 公开仓库地址、Flagship V7 总览、三大 Benchmark、实测证据与诚实边界声明 | 已就绪 |
| `docs/architecture.md` | 双轨可信 Agent、V7 多模态/跨文献/16 工具动态重规划/项目知识空间架构与全量 API 速查 | 已就绪 |
| `docs/technical_solution.md` | 核心技术实现、三大冻结 Benchmark（15+12+12）定量对照、在线 402 诚实披露、安全与 V7 长稳验收 | 已就绪 |
| `docs/deployment.md` | 环境依赖表、配置项表、统一 Windows 7.0.0 发行/源码/Docker 部署、评委 7 步体验路径与 FAQ | 已就绪 |
| `demo/demo_video.mp4` | 1080P 全流程实机演示视频（中文语音解说 + 同步字幕） | 已就绪（1920×1080，165.32 秒，H.264/AAC，完整解码通过） |
| `ecosystem/ecosystem_report.md` | openJiuwen 7 项核心能力使用（含前后对比）、6/6 v2.0.0 洁净沙箱 Hub 资产与上游 PR 实时状态 | 已就绪 |
| `presentation/defense.pptx` | 25 页决赛答辩 PPT（完整覆盖 Flagship V7 多模态/跨论文/15/15 修复/安全/长稳/生态与团队介绍） | 已就绪 |

## 五、快速体验与运行说明

详见 `docs/deployment.md`，以下为评委最简体验路径（全程 0 API 密钥）：

1. **Windows 7.0.0 统一发行版（免安装 ZIP 或 NSIS 安装程序，最推荐）**：解压免安装版或安装后运行 `论衡.exe`，点击左侧 **「研究工作室」**（或 `Ctrl+Shift+S` / `F6`）即可在应用窗口内 0ms 无闪烁体验完整 Flagship V7。
2. **源码双环境启动（Windows 10/11 + Python 3.11–3.13）**：
   ```powershell
   git clone https://github.com/abzzyyxcpht/LunHeng
   cd LunHeng\demo
   .\setup.ps1
   .\start.ps1
   ```
   浏览器访问 `http://127.0.0.1:8770`；或运行 `.\.venv\Scripts\python.exe -m prototype.desktop_app` 启动带内置研究工作室的原生桌面版。
3. **离线 CLI 一键体检与 V7 多模态/跨文献/质量/安全检查**：
   ```powershell
   .\.venv\Scripts\python.exe -m prototype.cli readiness prototype\data\real_sources\qasper_repaired.zip --no-git
   .\.venv\Scripts\python.exe -m prototype.cli v7-figures prototype\data\real_sources\dev\2105-03011\mutated.zip
   .\.venv\Scripts\python.exe -m prototype.cli v7-security
   ```
4. **Docker Compose 启动**：在 `demo/` 执行 `docker compose up --build`，浏览器打开 `http://127.0.0.1:8770`。

## 六、验证摘要与诚实边界

- **正式演示视频**：1920×1080，165.32 秒，H.264/AAC，完整解码通过。
- **V7 30 分钟持续稳定性**：V7 最终集成版实测连续运行 1815.6 秒（2026-12-15T12:19:35.026028+00:00 至 2026-12-15T12:49:50.631625+00:00），350 轮全链路循环（5311 次真实 API 请求），错误 0 项，预热后内存 49.21→216.13 MB（+166.92 MB），句柄 172→280，便携版启停探针全通过且 0 残留子进程。
- **全量回归与多端实测验收**：本轮后端 111 项、发布与工具 32 项，均通过。；V7+V6+V5+Desktop+MCP 17 套全量回归实测 **143/143 PASS（0 失败、0 跳过、95 子测试通过）**；三大科研闭环端到端实测 **3/3 PASS** + 5 视口零溢出；35 项 Playwright 旗舰/V7 UI 验收（26+9）全绿 0 报错；统一 V7.0.0 Windows 便携版/ZIP/NSIS 安装程序经中文含空格洁净目录全链路验证通过；18/18 安全不变量与 0 密钥审计通过。
- **社区贡献与外部条件实时状态**：6 类全满贯 v2.0.0 Agentic Hub 资产全部通过洁净沙箱 6/6 PASS，因平台需参赛者本人账号登录上传，当前如实标注为 **Pending Manual Upload**；上游 `openJiuwen-ai/agent-core` PR `#3731` 保持 `OPEN / MERGEABLE / license/cla: SUCCESS`（等待维护者合入），PR `#3729` 因上游已合入同类修复 `#3753` 显示 `CONFLICTING`；本机 DPAPI MiniMax 在线密钥实测返回 `HTTP 402 insufficient_balance_error`，按外部条件阻塞如实保留，绝不伪造在线评测成绩。
- **诚实边界**：论衡不替代学术同行评审，不作录用/拒稿、无依据综合打分或学术不端裁决；图表像素提取值绝不冒充原始实验数据；仅有元数据或摘要的引用绝不冒充全文验证；同源模型多角色不等价于多位独立人类专家。

## 七、团队介绍

**不爱吃冻梨队（科研赛道）**。团队聚焦科研论文投稿前真实生产力痛点，独立完成论衡确定性事实内核、V7 多模态图表与跨论文全文证据引擎、16 工具动态重规划自主 Agent（15/15 修复与 WAL 恢复）、深层质量与项目科研知识空间、openJiuwen 7 项核心能力与 WorkSwarm 深度集成、C++17 原生桌面内置 WebView2 防闪烁工作室、Windows 7.0.0 统一发行工程、6 类 v2.0.0 跨领域 Agentic Hub 资产与上游开源修复，并对全部代码、实验记录与能力边界声明负责。
