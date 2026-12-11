# 第三方依赖与来源声明

本文件按大赛 FAQ「需要说明但不公开的内容」要求，声明本作品使用的开源项目、依赖库、官方材料及其在本作品中的**具体作用**。

桌面应用使用 CPython 标准库 tkinter 和 Tcl/Tk 绘制系统窗口。Windows x64 发行版使用 Python Software Foundation 提供的 CPython 3.13.9 与匹配的 Tcl/Tk 8.6 组件。原发行版许可文件随运行时保留。Windows 安装向导由 NSIS 生成。桌面图像保留论衡印章与初赛天平图。工作台操作图标和配色预览由桌面程序绘制。源码及许可证见包内 source 和随附许可文件。

Windows x64 便携版随包提供 CPython 3.13.9、openJiuwen 0.1.19 的独立 SwarmFlow 引擎目录，以及 PDF 抽取、日志读写和模型 SDK 所用的 wheel。便携版直接运行同目录 `source` 中的业务源码。每个运行时归档的来源和 SHA-256 见 [锁定清单](tools/windows_portable/runtime-lock.json)。原始许可证位置和便携构建步骤见 [Windows 发行说明](tools/windows_portable/README.md)。
以下第 1 节记录通过 pip 安装的完整源码开发环境。便携应用的确定性预审使用本机规则内核，作者复核任务使用随包的真实 SwarmFlow 引擎，完整 WorkSwarm 服务和 openJiuwen Core 应用环境由源码安装路径提供。

- 编制日期：2026-10-20；材料工具版本于 2026-10-24 按固定清单与实际构建环境复核。
- 编制口径：版本号取自本机两个运行环境的 `*.dist-info/METADATA` 实测值；许可证取自同一文件的 `License-Expression` / `Classifier` 字段，标注「仓库声明」的以项目仓库 LICENSE 为准。
- 本作品自身的源码许可见同目录 `LICENSE`（Apache-2.0）。

## 1. 运行依赖（pip 生态，通过依赖声明安装，不复制其源码）

### 1.1 openJiuwen 生态

| 名称 | 版本 | 来源 | 许可证 | 在本作品中的作用 |
| --- | --- | --- | --- | --- |
| openjiuwen（agent-core） | 0.1.19.post2（应用环境） | https://github.com/openJiuwen-ai/agent-core | Apache-2.0（仓库 LICENSE 实测） | 应用核验层的图编排引擎：`openjiuwen.core.workflow` 的 `Workflow/WorkflowComponent/Start/End` 与连接语义，被 `prototype/jiuwen_semantic.py`、`prototype/jiuwen_counterevidence.py`、`prototype/jiuwen_adapter.py` 实际调用 |
| openjiuwen（框架环境） | 0.1.19（WorkSwarm 环境） | 同上（由 workswarm 0.2.7 声明依赖） | Apache-2.0 | SwarmFlow 运行时底座：`openjiuwen.agent_teams.workflow.engine.runner.run_workflow`，在隔离子进程中执行作者任务 |
| workswarm | 0.2.7 | https://github.com/openJiuwen-ai/jiuwenswarm | Apache-2.0（METADATA 实测） | 编排与人工关口运行时：`swarmflow` 包的 `map_parallel` / `human` / `phase` / `log` 算子与 journal/WAL；`prototype/swarmflow/lunheng_review_flow.py` 是被该引擎实际执行的流程定义 |

两个环境**不混装**：应用环境固定 `openjiuwen==0.1.19.post2`，编排环境固定 `workswarm==0.2.7`（其 Core 为 0.1.19）。见 `docs/workswarm-integration.md`。

### 1.2 模型与协议

| 名称 | 版本 | 来源 | 许可证 | 在本作品中的作用 |
| --- | --- | --- | --- | --- |
| anthropic（Python SDK） | 1.15.0 | https://pypi.org/project/anthropic/ | MIT | 唯一的模型调用通道，访问用户自选的 MiniMax Anthropic 兼容端点；仅在用户显式同意后发送稿件片段 |
| openai | 3.35.1 | https://pypi.org/project/openai/ | Apache-2.0 | openJiuwen / WorkSwarm 依赖链中的传递依赖；本作品不直接调用 |

### 1.3 文档、数据与工具链

| 名称 | 版本 | 来源 | 许可证 | 在本作品中的作用 |
| --- | --- | --- | --- | --- |
| pypdf | 6.21.1 | https://pypi.org/project/pypdf/ | BSD-3-Clause | PDF 文字抽取（`prototype/pdf_text.py` 的规范化管线）；不做 OCR |
| fastmcp / fastmcp-slim | 3.4.9 | https://pypi.org/project/fastmcp/ | Apache-2.0 | 将确定性核验能力暴露为 MCP 工具服务（`prototype/mcp_service.py`） |
| mcp | 1.30.0 | https://pypi.org/project/mcp/ | MIT | MCP 客户端/服务器协议实现，供上表的工具服务与其调用侧使用 |
| filelock | 4.2.4 | https://pypi.org/project/filelock/ | MIT | 作者回应的并发串行化（`prototype/swarm_worker.py` 的 `reply.lock`） |
| httpx | 0.28.1 | https://pypi.org/project/httpx/ | BSD-3-Clause | 模型与 Crossref 引文元数据核验的传输层；重定向关闭、信任环境变量关闭 |
| pydantic | 2.14.1 | https://pypi.org/project/pydantic/ | MIT | openJiuwen 组件 schema 依赖 |
| playwright | 1.64.0 | https://pypi.org/project/playwright/ | Apache-2.0 | 浏览器验收与演示录屏（`tools/verify_*.py`、`tools/record_demo.py`） |
| pytest | 9.1.1 | https://pypi.org/project/pytest/ | MIT | 仅开发期工具链；本作品测试一律使用标准库 `unittest` |

### 1.4 材料构建工具链（仅重建材料时需要，不属于原型运行依赖）

以下为 `requirements-materials.txt` 固定版本，已与当前材料环境逐项核对：

| 工具 | 版本 | 许可证 | 作用 |
| --- | --- | --- | --- |
| python-pptx | 1.0.2 | MIT | PPTX 创建与检查 |
| Pillow | 12.2.0 | MIT-CMU | 图片与预览拼图 |
| PyMuPDF | 1.27.2.3 | AGPL-3.0 或 Artifex 商业许可（双许可） | 开发期独立执行的 PDF 渲染/检查；不随包分发其二进制，不属于应用运行依赖 |
| Markdown | 3.10.2 | BSD-3-Clause | 技术报告 Markdown 转 HTML |
| playwright | 1.49.1 | Apache-2.0 | 材料环境的 Chrome 排版；与应用测试环境 1.64.0 分开 |
| pywin32 | 311 | PSF | 调用本机 PowerPoint 输出 PDF |
| lxml | 6.1.3 | BSD-3-Clause | Office XML 结构核验 |

Microsoft PowerPoint、Chrome、FFmpeg 为外部构建程序，不随提交包分发。上述材料工具按其各自许可独立安装使用；应用运行依赖以 `requirements.txt` 为准。

## 2. 官方材料（非 pip 依赖，随仓库附带）

| 文件 | 来源 | 处理方式 |
| --- | --- | --- |
| `submission_source/official_template.pptx` | 大赛官方中英文 PPT 模板（file_id `fe8d27fb92a641c59e87a6e9f1aa03e8` / `27a28b9812bc46f2b46e09f543d50a34`） | 原样保留，不修改、不再分发到其它许可；答辩稿基于其版式生成 |
| `data/参考_赛事规则/official_faq_2026-10-20.pdf` | 大赛官方 FAQ（file_id `3687aabd98844e2287c7442448082d03`，2026-10-20 02:02:59 发布，2,162,180 字节，SHA-256 `37E111299D8BA38EBAC57005AE754BD49D4BF7B7B8CE4FD82F0840D3261062C1`） | 原样存档用于规则核验 |
| `data/参考_赛事规则/official_faq_2026-10-16.docx` | 上一版官方 FAQ（file_id `85c3ce54a5de4747b0929b766575b8e2`） | 历史存档，已被 10-20 版取代但保留以还原核验时间线 |
| `data/参考_赛事规则/competition_public_snapshot_2026-10-16.json` | 官网公开读取接口响应快照 | 历史存档 |
| `data/参考_赛事规则/competition_detail_2026-10-20.json`、`competition_tabs_2026-10-20.json` | 官网公开读取接口响应（2026-10-20 重新获取） | 原样存档 |

## 3. 数据来源

| 数据 | 来源与许可 | 规模与用途 |
| --- | --- | --- |
| 合成案例 | 本项目生成，逐条标注 `synthetic: true` | 用于功能与工程验证。**不来自任何真实训练或真实投稿** |
| 冻结评测集 | 本项目生成，构造时未调用模型（`model_calls_during_design: 0`） | 用于端到端评测与消融对照 |
| SciFact 公开论文 | ACL Anthology，2020.emnlp-main.609 | 1 篇，署名见 `data/参考_赛事规则` 与 `ATTRIBUTION.md` 所在的公开论文目录 |
| QASPER 公开论文 | ACL Anthology，2021.naacl-main.365 | 1 篇，同上 |
| 真实读者/作者数据 | **没有** | 本作品未取得真实作者试用数据，材料中如实标注为空缺 |

## 4. 第三方代码占比自评

官方 FAQ Q40 要求第三方代码占**有效代码量 ≤ 30%**，但**未定义**「有效代码量」是否计入 pip 依赖、生成代码与官方模板。团队采用下列自评口径并如实标注这是**自评**而非官方口径：

- 分子（第三方）：仓库内**逐字复制**的第三方代码行数。
- 分母：团队自研源码的物理非空行数。

2026-10-20 历史快照的自评结果（不代表后续版本实时行数）：

| 项 | 行数 | 说明 |
| --- | --- | --- |
| 团队自研源码（`` 与 `v5/` 全部 `.py/.js/.html/.css/.ps1`） | 24,183 | `demo` 12,830 行（prototype 9,440 / tools 3,364 / 其他 26）；`v5` 11,353 行（prototype 8,032 / tools 3,309 / 其他 12）。`v5/output/` 是 `v5/{prototype,tools}` 的打包副本，不重复计入 |
| 逐字复制的第三方**代码**行 | 0 | 第三方能力全部通过 pip 依赖调用，未复制其源码 |
| 仓库内第三方**非代码**文件 | 4 类 | Apache-2.0 许可证全文、官方 PPT 模板、官方 FAQ PDF/DOCX、官网接口响应快照 |

按此口径，**逐字复制的第三方代码占比为 0%**。若评审采用「pip 依赖是否计入分母」的另一种口径，本作品的自研代码行数仍显著高于所声明的第三方部分；团队不声称某一种口径必然被采纳。

## 5. 借鉴但未复制实现的研究工作

以下系统提供了研究动机或方法参照，**本仓库不包含其任何实现代码**：

- **PaperQA2**（https://github.com/Future-House/paper-qa）：文献检索与带引用问答。全文检索或引用回答不能作为本作品首创。
- **ARIES**（ACL 2024）：审稿意见与论文修改的对应关系，提示表面改写可能未满足原意见。
- **arXivEdits**（EMNLP 2022）：科学写作的跨版本对齐与修改意图。
- **SciFact**（ACL 2020）/ **QASPER**（ACL 2021）：科学主张验证与文内证据问答的评测基础。

本作品当前贡献是可复核的工程组合：范围与证据绑定、反证条件、跨版本连续性、实际框架作者任务与恢复交付。**不主张优于上述系统，也不主张科学有效性。**

## 6. 其它声明

- 本作品源码由 AI 辅助开发，团队对提交的源码与全部表述负责。详见 `prototype/NOTICE`。
- 仓库内不含任何 API 密钥、令牌、数据库口令或个人隐私数据。凭据由用户在本机以 DPAPI 保存于工作区之外，示例见 `.env.example`。
- 公开论文以署名方式再分发（CC BY 4.0），署名文件与清单随仓库保留。


交付说明：上文 data/ 与 v5/ 路径描述开发仓库的历史来源，独立提交包不附带整个开发仓库。当前演示、公开论文署名与生态使用清单位于本目录 prototype/、docs/。


## 2026-12-06 真实 LaTeX 源稿语料

`prototype/data/real_sources/` 新增 8 篇公开论文的固定 arXiv 源工程。QASPER、ARIES、MARG、SciFact、CASIMIR、ReviewCritique、NLPeer 为 CC BY 4.0；PaperQA2 为 CC BY-SA 4.0。逐篇作者、标题、来源、许可 URL、固定版本、容器改动和三份 ZIP 的 SHA-256 见 `manifest.json` 与 `ATTRIBUTION.md`。

原版只做 tar/ZIP 容器规范化。缺陷版与修复版加入明确标注的合成 AuditProbe，不是原作者主张；这些派生文件按各自 CC 许可保留署名，BY-SA 内容不以 Apache-2.0 覆盖其原许可。BY-NC-SA 和仅 arXiv 非独占授权的候选已排除，未纳入衍生评测语料。

## 2026-12-06 视频工具链

1080P 实录与视频完整解码使用工作区内的 `imageio-ffmpeg==0.8.2`（BSD-2-Clause，上游：https://github.com/imageio/imageio-ffmpeg）及其携带的 FFmpeg 二进制。该组件已加入 `requirements-materials.txt`，只用于材料重建与验收，不是论衡应用运行依赖。FFmpeg 各构建及编解码库保留其各自许可，不随正式材料 ZIP 再分发。
