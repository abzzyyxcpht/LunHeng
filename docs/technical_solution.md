# 论衡（LunHeng）核心技术方案（Flagship V7）

## 1. 场景痛点与从 V6 到 V7 的战略跃迁

V6 已建立五类证据桶、12 类节点图谱、8 类跨版本失效、12 工具动态重规划与 15 案例冻结集。V7 瞄准真实科研投稿与复核中最具挑战性的四大纵深痛点，完成**从文本证据走向多模态证据、从单篇论文走向跨文献全文验证、从局部漏检走向 15/15 泛化闭环、从单次验收走向统一 Windows 正式封版**的全面跃迁：
1. **科研图表证据盲区**：正文宣称“方法显著提升”或给出数值，但关键柱状图/折线图/多子图存在相反趋势、误差棒高度重叠或与表格数据冲突；
2. **引文“真文献、假支持”风险**：DOI 有效但被引全文研究条件更窄（适用范围过度泛化）、与正文论断矛盾，或同一团队/数据集的衍生论文被重复计为多条独立证据；
3. **Agent 规划器 3 类覆盖缺口与在线评测诚实治理**：V6 编排器在 `BENCH-10/12/13` 存在漏检，且在线模型评测需严格隔离离线基线、防御隐私外传并如实分类余额不足（HTTP 402）与未配置状态；
4. **深层学术论证质量、项目长期记忆治理与生产级发行一致性**：既要识别过度因果推断与统计复算缺口（绝不代作者自动改写），又要防止 Agent 越权篡改项目确认事实，同时保证 Windows 便携版、免安装 ZIP 与 NSIS 安装程序严格同源且在洁净中文路径零故障运行。

## 2. 核心技术实现（Flagship V7）

### 2.1 多模态科研图表智能引擎（`multimodal_figure_engine.py`）
- **统一多格式提取与安全校验**：支持 PDF 嵌入图（`pypdf`）、DOCX、LaTeX ZIP（含 QASPER 真实工程 `qasper_learning_curve.png` / `qasper-fig1.pdf`）与 PNG/JPEG/TIFF/SVG；对 SVG 执行恶意 `<script>`/`on*`/`javascript:`/`<!ENTITY>`/`<foreignObject>` 静态拦截，对光栅图强制像素/尺寸上限。
- **结构解析、数值估算与 Figure-to-Claim 核验**：解析图表类型、坐标轴、物理单位、图例、多子图面板 `(a)/(b)` 与误差棒；明确区分 `raw_data`、`image_estimated`、`model_inferred`、`human_confirmed` 四类数值来源并记录坐标映射误差范围；对低分辨率、模糊图或显微图诚实返回 **“图表结构无法可靠识别，需要人工检查。”**，所有解析节点无缝接入统一多模态证据图谱。

### 2.2 跨论文全文证据验证引擎（`cross_paper_evidence.py`）
- **5 级访问权限 + 5 级支持判定**：严格区分 `metadata_only`、`abstract_only`、`open_fulltext`、`user_authorized_fulltext`、`restricted_paywalled` 与 `directly_supported`、`partially_supported`、`contextually_supported`、`contradicted`、`unverifiable`，绝不将摘要或受限文献伪装为全文核查。
- **条件匹配、分歧保留与伪独立去重**：对比研究对象、样本群体、实验条件、方法与终点，识别适用范围扩大并输出规范提醒（*“原文证据仅支持特定研究条件，当前表述可能存在适用范围扩大。”*）；对多篇文献正反结论同步展示并保留分歧；通过作者重叠/同数据集指纹识别非独立衍生来源；内置抗 SSRF 域名白名单、SQLite WAL SHA-256 缓存与外部全文 Prompt Injection 隔离。

### 2.3 16 工具能力注册中心与 BENCH-10/12/13 泛化根因修复（`tool_registry.py` + `v7_planner_tools.py` + `agent_orchestrator_v6.py`）
- **根因定位与通用修复**：V6 `agent_orchestrator_v6` 在无证主张（`BENCH-10`）、跨版本证据失效（`BENCH-12`）与审稿回复错配（`BENCH-13`）漏检的根因在于缺少通用主张强度/回复核验工具注册且执行上下文未透传修订稿与回复草稿。V7 增量注册 `claim_strength_audit`、`rebuttal_verification`、`multimodal_figure_audit`、`cross_paper_verification` 四项通用工具（共 **16 项声明式工具**），并升级动态重规划触发逻辑与修订上下文透传；源码扫描确认 **0 案例 ID 硬编码**，并通过未见跨学科稿件泛化测试验证（9/9 专项测试 PASS）。

### 2.4 深层科研质量审查与项目级科研知识空间（`deep_quality_engine.py` + `project_knowledge_space.py`）
- `deep_quality_engine.py` 检出 6 类结论强度与因果/样本外推风险（强制 `auto_rewrite_applied=False`，绝不替代作者改写），实现 4 类统计验证分级（可确定性复算 SE/95% CI/z-p 值 vs 仅一致性检查），输出 8 维复现性缺口与 9 项投稿包结构检查。
- `project_knowledge_space.py` 在 `projects.sqlite3` 建立严格 `project_id` 隔离的项目资产表与研究记忆表，支持跨稿件 4 类差异冲突检测，并在服务端强制执行 **HTTP 403 作者独占门禁**——任何 Agent/模型均无法直接写入或修改 `confirmed_fact`。

### 2.5 18/18 安全纵深、首启性能根治与 Windows 7.0.0 统一发行
- `v7_security_compliance.py` 新增 12 项多模态与跨文献安全不变量（恶意 SVG、XXE、像素炸弹、ZIP 穿越、SSRF、Prompt Injection、未授权外传拦截、密钥零泄漏、跨项目隔离、作者独占门禁、审计完整性与安全配置），叠加 V6 6 项不变量达成 **18/18 PASS**，并导出 CycloneDX 1.5 SBOM（`demo/evidence/security/sbom_v7.json`，179 组件，2 项缺元数据诚实标 `UNKNOWN`）。
- 洁净环境实测定位并修复 `ecosystem_telemetry.py` 顶层急切导入 `openjiuwen` 导致首启加载 QASPER 耗时 >30s 的瓶颈（改为按需延迟导入后降至 <1s），并在 `build_desktop_release.py` 补齐 `ecosystem/` 随包分发与统一 `release-manifest.json`。

## 3. V7 三大冻结科研 Benchmark 与诚实在线评测对照

### 3.1 核心 15 案例冻结集四模式定量对照（3 轮重复，0 LLM / \$0）

数据源：`demo/evidence/benchmark/v7_multi_model_eval.json`（`lunheng.multi-model-eval.v7`，`N=15`，`R=3`）：

| 执行模式 | 通过率 | Precision | Recall | F1 | Evidence Grounding | Citation Acc | FPR | Hallucination | WAL Recovery | P50 / P95 延迟 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`pure_rules_v5`**（纯规则基线） | 6/15 | 0.8333 | 0.3846 | 0.5263 | 0.8750 | 0.3333 | 0.5000 | 0.6667 | N/A | 1.63 / 83.63 ms |
| **`v5_consistency_stack`**（V5 一致性栈） | 10/15 | 0.9000 | 0.6923 | 0.7826 | 0.9091 | 0.3333 | 0.5000 | 0.6667 | N/A | 3.95 / 195.10 ms |
| **`v6_evidence_intel`**（V6 证据智能） | **15/15** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** | N/A | 4.20 / 186.80 ms |
| **`v7_agent_planner`**（V7 16 工具修复规划 Agent） | **15/15** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0.0000** | **0.0000** | **1.0000 (5/5)** | 104.73 / 512.06 ms |

### 3.2 V7 新增多模态图表（12 例）与跨论文全文（12 例）冻结集实测

| 冻结基准集 | 样本量 | 通过率 | 核心实测指标 | 诚实边界说明 |
| --- | --- | --- | --- | --- |
| **V7 多模态科研图表基准**（`v7_multimodal_receipt.json`） | 12 案例（含 QASPER 实图、双系列图、误差棒、多子图、低清/显微图、恶意 SVG） | **12/12 (100%)** | 结构识别准确率 `1.0000`；平均数值误差 **`0.193%`**；图表定位 `1.0000`；图文一致性 `1.0000`；FPR/FNR `0.0000`；人工复核触发率 **`50.0%`** | 含 6 例刻意构造的低清/显微/复杂图，验证引擎不猜测并诚实触发人工检查 |
| **V7 跨论文全文证据基准**（`v7_cross_paper_receipt.json`） | 12 案例（含 QASPER/CASIMIR CC BY 4.0 全文、条件泛化、矛盾冲突、同团队去重、付费墙/纯元数据、注入攻击） | **12/12 (100%)** | `Precision/Recall/F1 = 1.0000`；5 级支持准确率 `1.0000`；非独立去重 `1.0000`；不可核验诚实率 `1.0000`；幻觉率 `0.0000`；平均延迟 `35.64 ms` | 0 外部网络调用；离线验证引擎不将仅摘要/受限文献误判为全文支持 |

### 3.3 真实在线多模型评测诚实披露（外部条件阻塞）

- 隐私外传门禁 `allow_external_transmission=False` 默认阻断全部 7 组外部配置；在授权探活本机 DPAPI MiniMax 凭据时，真实远程接口（`https://api.minimaxi.com/anthropic/v1/messages`）在 `MiniMax-M3.1-Flash-Preview`、`MiniMax-M2.5`、`MiniMax-M2.7` 上均返回真实 **`HTTP 402 insufficient_balance_error`**（已验证协议结构正常，属账户余额不足而非代码协议缺陷），系统如实分类为 `blocked_insufficient_balance`；其余 DeepSeek/Qwen/Claude/ModelArts 未配置密钥，如实分类为 `unconfigured_needs_api_key`。
- 严格遵循科学诚信：绝不使用离线规则或 Mock 填补在线模型得分，绝不虚构 Token 与费用；历史实机联网 DeepSeek V4.1 Flash（`deepseek-v4.1-flash`）CASIMIR 调查完整记录另独立留存于 `demo/evidence/subproject_a/live_deepseek_e2e.json`。
- **小样本声明**：上述 15/12/12 冻结集 100% 通过仅代表该受控冻结评测集上的可复现表现，**不代表真实开放学术论文场景的 100% 通用科研准确率**。

## 4. 全链路工程验收与可复现证据链

| 验证维度 | 实测结果与可核验路径 |
| --- | --- |
| **17 套全量回归（V7+V6+V5+Desktop+MCP）** | 本轮后端 111 项、发布与工具 32 项，均通过。；17 套全量回归实测 **143 / 143 PASS（0 FAIL、0 SKIP、95 子测试通过）**，完整原始日志留存于 `release/V7/validation/17-suite-regression-report.md` |
| **三大科研闭环端到端 + 五视口 UI 验收** | **3 / 3 端到端科研闭环 PASS**（图表图文冲突、跨论文全文不支持/去重、多 Agent 规划+HITL 审批），5 视口（1920×1080 至 390×844）零溢出，叠加 26+9 项旗舰/V7 UI Playwright 验收全绿 0 报错 |
| **Windows 7.0.0 三发行物洁净环境验收** | 便携版（首次+重启持久化读回）、免安装 ZIP（中文含空格路径零开发环境变量）、NSIS 安装程序（静默安装→运行→静默卸载→用户数据保留）全量通过，统一 `release-manifest.json` 源码树与启动器 SHA-256 100% 一致 |
| **V7 最终集成版 ≥30 分钟真实长稳实测** | V7 最终集成版实测连续运行 1815.6 秒（2026-12-15T12:19:35.026028+00:00 至 2026-12-15T12:49:50.631625+00:00），350 轮全链路循环（5311 次真实 API 请求），错误 0 项，预热后内存 49.21→216.13 MB（+166.92 MB），句柄 172→280，便携版启停探针全通过且 0 残留子进程（完整起止时间戳、逐分钟 Win32 RSS/句柄/DB 曲线与便携版生命周期探针留存于 `demo/evidence/soak/v7_30min_soak_final.json`） |
| **安全纵深、SBOM 与 6/6 Hub v2.0.0 沙箱** | 18/18 安全不变量通过、0 密钥泄露、179 依赖 CycloneDX 1.5 SBOM（`sbom_v7.json`）、6/6 Agentic Hub v2.0.0 ZIP 洁净沙箱 PASS（`v5_clean_env_audit.json`） |
| **正式演示视频** | 1920×1080，165.32 秒，H.264/AAC，完整解码通过 |

## 5. 已知限制与后续演进方向

1. **当前边界与外部限制**：① 在线多模型对照评测因本机 MiniMax 账户 `HTTP 402` 余额不足且未配置其他厂商密钥处于外部条件阻塞，补足余额或配置密钥即可一键触发实测；② 6 套 v2.0.0 Hub 资产处于待人工登录平台上传审核状态；③ 不支持扫描 PDF OCR、复杂光栅图原始实验数据替代或学术创新性评审；④ 上游 PR `#3731` 待维护者合入。
2. **后续演进**：补足在线评测额度完成多厂商真模型 A/B 对照；完成 Agentic Hub 公开上架；持续扩展跨学科多模态论文语料并探索跨平台桌面构建。
