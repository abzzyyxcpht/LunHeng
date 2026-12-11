# 论衡 LunHeng · DEMO

面向投稿前自查的研究者和课题组。不爱吃冻梨队开发。

**2026-12-02 桌面版**　在 `首次交付/2026-12-02-Windows版` 选择 Windows 安装包或免安装包。Windows 本机可直接双击「04_本机免安装体验/论衡.exe」。本版使用 Windows 原生桌面窗口，支持初审、修订、报告、作者任务、设置和助手。启动和稿例步骤见「06_使用说明与验收/桌面使用手册.pdf」。在配备 tkinter 的源码环境运行 `python -m prototype.desktop_app`。下文也保留了开发者使用网页与 CLI 测试同一套规则的方法。

将论文和实验记录载入工作台，逐条核对正文、表格和实验清单。工单保留原文位置；作者交回修订稿后，可以查看哪几处问题已经关闭，哪些仍缺依据。本机核查、定向复核和报告导出均可离线完成。

openJiuwen Core 负责把五类规则检查汇集成一次预审。WorkSwarm 的 SwarmFlow 在本机运行并行检查，保存等待作者回应的位置，并在收到修订后继续执行。在线模型服务需单独配置和确认。[组件、版本及复现路径](docs/ecosystem-usage.md)

## 安装与启动

推荐Windows、Python3.13（支持范围3.11—3.13）。首次安装需要联网下载依赖。

```powershell
.\setup.ps1
.\start.ps1
```

开发中可运行 `python tools/dev_snapshot.py create` 留存当前源码、输入样例和回归脚本。工具会在 `.local/recovery/` 新建 ZIP，逐个文件核对 SHA-256。使用 `python tools/dev_snapshot.py verify <快照路径>` 可以再次校验。解压后从 `quickstart.py` 启动基础工作台。提交视频、答辩材料、用户会话和本机环境单独保管。

打开 http://127.0.0.1:8770 。`setup.ps1`创建两个互相隔离的环境：应用`.venv`固定openjiuwen 0.1.19.post2；编排`.workswarm-venv`固定workswarm 0.2.7及其openjiuwen 0.1.19。不要混装。开发机器也可通过`LUNHENG_WORKSWARM_PYTHON`指定已有运行环境；独立交付默认使用源码目录内的环境。

安装脚本支持从 Windows `py` 启动器寻找 Python 3.11—3.13，也可用 `setup.ps1 -Python C:\path\python.exe` 显式指定。安装失败会立即停止；启动前检查应用依赖版本，诊断会显示缺少的包及修复命令。仅安装应用可使用 `setup.ps1 -AppOnly`，作者任务仍需完整编排环境。

只体验基础规则时可运行 `python quickstart.py`。它会打开本机网页，默认端口被占用时会改用空闲端口。独立源码默认将会话存入 `.local`。从解压包内的 `source` 运行该脚本时，默认沿用 EXE 的本地用户目录。可用 `--data-dir` 指定其他位置。PDF 导入、模型及 SwarmFlow 作者任务需要对应依赖。完整环境检查：

```powershell
.venv/Scripts/python.exe -B tools/check_environment.py --require-workswarm
```

## 提交包入口

桌面交付目录下的「01_比赛提交」包含官网上传用 ZIP，「02_安装包」与「03_免安装包」分别放置 Windows x64 安装向导和便携 ZIP。「05_演示与答辩」包含桌面实机视频与项目材料。「06_使用说明与验收」收录手册和Windows 实测记录。早期浏览器版本使用 `评审导览.html`。

## 首次体验

首页的“打开稿例”提供 Word、LaTeX、PDF 和离线审计包，每份在独立标签页打开。选择 **Word 稿例** 可以核对一处摘要与表格的准确率冲突。选择 **LaTeX 稿例**，点击“开始本机核查”，再点“核对正文与表格”，可看到摘要的 `92.4%` 与表 2 的 `91.4`。两个稿例都附修订稿，载入后提交作者回应即可复核。

希望读真实论文时，选择 **QASPER 公开论文**，核查后点“打开数值底稿”。选择 **已保存的离线数值摘录** 则直接查看 P3 中被保留的 `95%` 和被排除的 `98%`。这些稿例均可离线核查。PDF 导入使用安装环境中的 pypdf。

1. 首页显示当前稿件名称、材料类型、段落数和测试记录数。可以直接核查示例，也可以把一份稿件和配套实验 CSV 一起拖入，再点击“开始本机核查”。任一文件读取失败时，整批保留在导入前的状态。
2. 从“定位问题与证据”进入工单。点击原文依据后，旁注会显示当前读到第几处；使用“上一处”“下一处”即可在同一张工单的正文、表格或实验清单间核对。“返回这条工单”回到先前的位置。模型意见和修订对照也可从引文返回来源。某段内有多处相同文字而记录未给出具体位置时，页面会说明仅定位到段落。
3. 点击“修订复核”，填写作者回应。内置示例可直接载入示例补证版本。自己的稿件可在此选择修订材料，再提交复核。
4. 在“本轮新增关闭”中并排核对原稿与修订稿。点击“定位修订原文”可查看改动所在的段落、表格单元格或实验记录，再点“返回这处对照”继续核对。作者报告保留两版摘录和出处，审计包可用于离线回放。
5. 点击“预览报告”查看全文。点行动清单中的问题标题可直达对应证据，“返回清单”会回到同一行。离线 HTML 支持相同操作，纸质报告和 Markdown 可按 A01、A02 等编号核对。打印或保存为 PDF 使用浏览器的打印窗口；下载 HTML 可离线阅读，下载 Markdown 可继续编辑。在“复审记录”中点击已保存会话的稿名，可以查看当时的报告，当前草稿和未提交的作者回应会保留。

XNet 稿例中，摘要的准确率从 `92.4%` 改为 `91.4%`，结果表的数值没有变。表 1 的测试集样本数从 `9,000` 改为 `10,000`，这一处修改同时消除了正文与表格的矛盾，也使划分之和与合计相符。显著性工单中改动的是结论里的 `not`，报告的 p 值仍为 `0.08`。如果手里的审计包只有末版，工作台仍显示关闭记录，前后对照需要同一条审查链上的前版快照。

在“复审记录”中可按稿名查找已保存的会话，每页 8 条，最近保存的排在前面。点击稿名可预览报告；要继续核对旧稿并保留手头的编辑，点“更多 → 新标签页打开”。“下载审计 JSON”会导出所选记录的全部版本和附件，可在另一台电脑上导入。移除前可以先下载备份；确认移除只影响列表中选中的那一次保存。

页面支持地址片段导航、浏览器返回、键盘焦点和移动屏幕。导出只针对已核查材料；修改后先复核。同一材料的任务结果载入、撤销和自动会话备份均保留多角色评审团记录，换材料则清空当前候选，旧记录留在备份中。

撤销载入同时恢复未提交的作者回应、JSON 编辑草稿及编辑器展开状态。引文核验记录需与当前引用身份相符；不能把另一份引用的旧核验结果带入新稿。评审团共享同一段引文时，界面和作者报告仍保留各角色的原始建议，组状态不等于每条建议分别获支持。

## 质量总览、证据图谱与档案

完成一次核查后，顶部命令栏会显示真实的质量快照：工单总数、高风险未决、证据锚点覆盖、来源可追溯率和解决率。指标由 `POST /api/insights` 从当前审查即时计算，口径随响应返回并在“质量总览”页展开；分母为零时显示“—”，不伪造百分比。

- **质量总览**（`Alt` + `9`，或命令栏“质量总览”）：六个 KPI、五类规则实际执行覆盖、7 项投稿准备清单、工单状态与严重度分布、高风险未决和证据缺口。清单只描述本次自查记录，不预测质量或录用。点击缺口工单可直接跳到图谱。
- **证据图谱**（`Alt` + `8`）：保留工单 → 稿件位置 → 来源文件/页/行的三层关系图，并提供完整证据链与复核时间线。规则、模型候选、评审团、反证和作者决定分别标记；定向复核明确列出实际重算与沿用的角色。
- **工单分诊**：按严重度、规则类别、处理状态和稿件位置组合筛选，支持严重度/位置/状态排序；分类直接来自 role/rule id，不让模型重新判定。
- **稿件档案**（“复审记录”页顶部）：`GET /api/dossier` 汇总每份已保存会话的材料标题、页数、来源数、工单/高风险/已解决数量、锚点覆盖、解决率和版本深度。卡片可直接打开或下载审计 JSON。

完整设计与边界见 `docs/flagship_upgrade.md`。这些视图只读：不修改审查、不关闭工单、不调用模型。图谱节点来自 `anchors` 与 `source_path/source_ranges`，没有锚点的工单会如实标为“无法定位”，不会画一条猜测的连线。

### 本地操作助手、命令与草稿

- 命令栏“助手”通过本地确定性工具回答未解决工单、逐字证据、上次复核、关联工单和剩余工作，并给出可直接执行的跳转。该面板不调用模型，不修改或关闭工单。
- `Ctrl/Cmd + K` 除搜索页面、工单与会话外，也可定位高风险未决、保存会话、预览报告和打开完整证据链。
- 修改材料或填写作者回应后，浏览器用 IndexedDB 保存本地草稿。刷新后由作者选择恢复或丢弃，不静默覆盖；原始二进制附件不在草稿恢复承诺内。
- 模型任务 ID 可在刷新后续查。`jobs.json` 只保存安全状态元数据，不保存任务参数或模型结果；服务重启后旧 queued/running 任务明确标为已中断，需重新发起。WorkSwarm 人工等待点仍由 journal/WAL 真恢复。
- Windows 桌面“质量与证据”主窗口内工作页复用同一投影；研究助手显示并绑定当前稿件 session 与版本，复核完成后自动同步。
- 首页采用编辑式稿件工作区：正文 15px、原稿 16px、工单 14px，连续内容区替代卡片墙；最近保存可直接恢复，预审/恢复/草稿/助手的旧响应统一按工作区代次丢弃。

## 在公开论文中核对一个数字

阅读 PDF 时可点击旁注或段落旁的“原 PDF 第 N 页”，在浏览器新标签页核对原始版面。页码图也能打开指定物理页，点击页码不会更改核查范围。恢复审计包后，若本页尚无原文件，可在页码图旁选择“关联原 PDF”。工作台在本机核对文件内容后启用链接；稿件、工单和已保存的选页保持原状。

将随包的 [QASPER 论文 PDF](prototype/data/public_papers/2021.naacl-main.365.pdf) 拖入工作台，运行本机核查，然后展开数值底稿。第一页摘要写到 5,049 个问题、1,585 篇论文。程序能定位这两个数字，但规则无法把它们归入训练集或测试集的样本量，所以它们保留在待辨认项中。点击数字即可回到原段。需要模型协助时，可另行选择这一段并确认发送。[论文来源与许可](prototype/data/public_papers/ATTRIBUTION.md)

## 核对 Word 稿件

将 `.docx` 拖入工作台，也可以一起放入配套的预测 CSV。随包的 [Word 初稿](examples/XNet_初稿.docx) 在正文第 3 段报告准确率 `92.4%`，第 1 张表的第 3 行第 2 列列出 `91.4`，单位写在表头。核查后点击工单即可往返两处。载入[修订稿](examples/XNet_修订稿.docx)并提交回应，可以在作者报告中看到摘要改为 `91.4%`，表格数值沿用初稿。

定位使用 Word 主正文的段落顺序和表格行列。图片、公式、批注、页眉页脚与脚注正文都在本次读取范围之外。遇到无法还原行列的复杂表格，导入提示会列出表格序号。正文里还有修订痕迹时，请先在 Word 中逐项接受或拒绝，再另存一份用于核查的副本。Word 导入只需 Python 标准库。

## LaTeX 源文件与表格

真实论文的数字大多在表格里。直接导入 `.tex` 源文件（按钮或把文件拖进窗口均可），工作台按结构读取：

- 章节、正文段落、图注和参考文献条目各自成块，并保留源文件行号；注释、作者信息与行间公式不读数字。只替换无参数的文字宏（如 `\newcommand{\ours}{XNet}`），源文件只作为文本读取，**不编译、不执行**。
- `tabular`、`tabular*`、`tabularx` 和 `longtable` 中的单元格按列头、行名和表题读取，支持 `booktabs`、`\multicolumn`、`\multirow` 及 `\resizebox`。跨页重复表头和页脚会从数据行中排除。Markdown 管道表使用同一套数值规则，代码围栏内的示例表会跳过。
- 数值一致性审查员据此比较**正文与表格**、**两张表格之间**的同一数值，并检查表内各划分之和与合计。正文须在数字左侧点名该行的方法（或用 we/our 指代标为 ours 的行）才比较；比较对象（over/than/vs 之后）、别的数据集、带条件的行（w/o、ablation…）一律不比。
- “原稿”栏以三线表呈现表格；点工单中的定位按钮，冲突单元格以朱色标出。

示例：`prototype/data/latex_showcase.tex`（合成稿件，埋入 4 处矛盾）与 `latex_showcase_revised.tex`（作者改正版）。拖入前者开始预审得到 4 张已确认工单；再拖入后者并提交复核，4 张全部关闭。

### 真实多文件 LaTeX 工程

可上传 `.zip` 源工程。读取器在内存中跟随 `\input`、`\include` 和 `\subfile`，不编译、不执行 TeX；路径穿越、循环、缺失引用、加密条目、链接、异常压缩比和超限输入会被拒绝。工单、修订对照和报告保留来源文件、文件哈希、行范围及表格单元格位置。单 `.tex` 的旧审计格式保持兼容。

桌面首页的“真实源稿”使用 QASPER 开放许可工程，并明确标注加入的 AuditProbe 合成冲突。`prototype/data/real_sources/manifest.json` 记录 4 个开发工程和 4 个冻结工程的来源、许可、三份文件哈希与改动。探针指标不是自然缺陷检出率；冻结组原稿的一处规模歧义疑似规则误报，已在 `evidence/real_sources/holdout_manual_review.json` 单独披露。

```powershell
.venv\Scripts\python.exe -m prototype.cli check prototype\data\real_sources\dev\2105-03011\mutated.zip --audit source-before.json
.venv\Scripts\python.exe -m prototype.cli recheck prototype\data\real_sources\dev\2105-03011\repaired.zip --previous source-before.json --response "修复合成探针" --audit source-after.json
.venv\Scripts\python.exe -m prototype.cli verify source-after.json
```

最终本机验收（2026-12-09）：758 项后端、95 项工具、八组浏览器 233 项检查通过，另有真实源稿 UI 6 项和 Core/SwarmFlow/MCP 4 项通过。旗舰层升级与设计层收口后已重建 Windows 成品并重录 1080P 视频；新增 `prototype/web/design.css` 统一 Token，并修掉滚轮被内层面板锁死的根因（`overscroll-behavior: contain → auto`，5 处）；最终 30 分钟长测（1801.8 秒 / 683 轮 / 0 错误 / 双评委）见 `evidence/final/soak_30min_final11.json`。
桌面端把设置、命令搜索、研究助手与证据夹改为**主窗口内的工作页面**（顶部「‹ 返回工作台」，Esc 返回），不再另开窗口；页头随字号自适应，100%/125%/150% 与 880×640 压力场景均通过 DPI 验收。

**2026-12-10 编辑式升级**：首页以稿件与工单为中心，正文 15px、原稿 16px、工单 14px，连续纸面替代卡片墙。质量页显示规则覆盖与投稿清单，完整证据链区分规则、模型与作者。预审、恢复、草稿和助手统一 `workspaceEpoch`，防止旧响应错绑新工作区；模型及嵌套证据逐字校验。桌面助手同步当前 session 与版本，窗口不足时折叠启动卡但保留工具菜单。当前实测后端 766 项、工具 110 项、浏览器与视觉 192 项，Windows 96/120/144 DPI 与安装卸载通过；最终 EXE 长测 1800.10 秒、691 轮、0 错误。详见 `../决赛交付/升级交付报告.md`。

演示视频随后按旁白实际时长重录：1920×1080、106.08 秒、H.264/AAC，七段旁白说完再切场景；真实源稿与同一 SwarmFlow 运行恢复均保留，完整解码和 Chrome 播放通过。

## 命令行：pre-commit / CI 门槛

与网页共用同一内核，不调用模型、不联网：

```powershell
.venv\Scripts\python.exe -m prototype.cli check prototype\data\latex_showcase.tex --audit audit.json
.venv\Scripts\python.exe -m prototype.cli recheck prototype\data\latex_showcase_revised.tex --previous audit.json --audit audit2.json --html report.html
.venv\Scripts\python.exe -m prototype.cli verify audit2.json
.venv\Scripts\python.exe -m prototype.cli report audit2.json --html author.html
```

从旧记录重新出报告时，只需审计 JSON。把“复审记录 → 更多 → 下载审计 JSON”得到的文件传给 `report`，可离线还原这次保存的版本、作者回应和数值摘录。省略输出选项会把 Markdown 写到标准输出，也可以用 `--markdown author.md` 保存到文件。成功生成报告时退出码为 0，即使稿件里仍有待处理的工单。

`check` 有“已确认”工单时退出码为 1，输入不可用时为 2，可直接作为 pre-commit 钩子或 CI 步骤；`recheck` 说明哪些工单关闭、哪些仍在；`verify` 逐环重算审计包哈希链。稿件在 Git 仓库中时自动记录提交、分支、远端和“文件与提交一致 / 有未提交的修改”（不是签名）。命令行写出的审计包可在工作台“复审记录 → 导入审计 JSON”打开。

## 可恢复的作者任务

1. 打开默认合成稿件，在“作者复核任务”点击“以当前材料开始任务”。实际框架并行运行数据、统计、范围、引文和数值一致性五类规则。
2. 任务进入“等待作者回应”。刷新浏览器，选择“恢复任务”，等待点不会丢失。
3. 可以仅提交解释，观察材料未变时问题仍保留；也可先在“证据预审→结构化输入”导入`prototype/data/sample_revision.json`。
4. 勾选使用当前工作区材料，说明实际修改，点击“提交回应并继续复核”。框架恢复人工轮次，规则按材料变化定向复核。
5. 点击“载入此任务结果”，查看原有证据定位与历史，再点击顶部“作者报告”。下载的HTML可独立打开或打印成PDF；审计JSON另行导出用于机器复核。

模型审查、全文范围外反证和跨版本证据追踪继承V5，仍需单独确认发送材料。已保存真实模型记录可从`examples`导入；它们是历史结果，不计为本版新模型试验。

## 模型专家评审团

`prototype/expert_panel.py` 实现了四角色盲审 → 逐字证据闸门 → 交叉质询 → 程序化确定性裁决，并保留每个角色的原始输出以便离线重放。界面上的"模型评审团"面板需要单独同意后才会调用模型。评审团意见是**待人工确认的候选**，不写进规则工单，也不进入审查对象的哈希链；与确定性规则分开呈现、分开统计。

诚实边界：四个角色由**同一个后端模型**扮演，不是四位人类专家，也不是四个不同厂商的模型。

每角色每轮的输出若不满足结构约定，会追加**一次**格式修复请求：只回传该轮 JSON Schema、模型自己的被拒原文与该角色自己的任务描述，不含稿件与他角色意见，也不含任何案例特有信息。因此每篇最多 **16 次**模型调用（4 角色 × 2 轮 × 最多 2 次）。修复请求不是重试循环，修复后仍不合规则该角色照旧记为失败，不降级、不伪造、不复用其他角色的输出。

## openJiuwen 生态使用

`docs/ecosystem-usage.md` 给出逐项清单：组件、版本、用途、状态（已实测并随包复现／已实测但需联网或额外凭据／未接入）与证据文件路径，并附评委可复现命令。核验能力另以 MCP 工具服务暴露（`tools/serve_mcp.py --check` 可自检）。

## 按段摘录数值主张

现场离线演示可将 [数值主张摘录示例](examples/数值主张摘录_离线演示.json) 拖入工作台，再打开“联网与模型”。这份合成稿附有两个手工编写的候选。点击 `95%` 旁的“定位原稿”可看到 P3 中的数字，展开“未采用原因”可核对原文中没有的 `98%`。导入示例不调用模型，会替换当前工作区。

在“联网与模型”页的“数值主张摘录”里选择一段正文、图注或表格。面板会显示将发送的原文及模型名称。勾选同意后点击“提取本段数值”，每次只发送所选段落的编号和文字，最多 6000 个字符。点“定位原稿”可查看数字在原句或表格中的位置。模型改写了数字、引文出现多次或同一位置重复上报时，可以展开查看未采用的原因。

每段保留最近一次成功摘录。下载作者报告可阅读摘录，导出审计包可留存并在网页或 CLI 中复核。改稿后需要针对新版本重新提取。摘录只校验引文与数字的位置，科学含义和遗漏项仍需作者判断。CLI 的 `check` 和 `recheck` 可用 `--claim-extractions` 读取该稿已有的摘录，`verify` 会离线重算其位置。

## 配置模型

```powershell
.\tools\configure_model.ps1
```

当前适配器仅支持已验证的MiniMax Anthropic协议；配置见`config/model.json`，不宣称已适配任意OpenAI兼容服务。凭据隐藏输入并保存到工作区外当前用户DPAPI存储，Linux/macOS可使用`LUNHENG_API_KEY`。不要把凭据写入材料或提交包。

## 验证与证据

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m playwright install chromium
.venv/Scripts/python.exe -B tools/validate_release.py
.venv/Scripts/python.exe -B tools/verify_v4_ui.py
.venv/Scripts/python.exe -B tools/verify_v5_ui.py
.venv/Scripts/python.exe -B tools/verify_counterevidence_ui.py
.venv/Scripts/python.exe -B tools/verify_demo_ui.py
.venv/Scripts/python.exe -B tools/verify_panel_ui.py
.venv/Scripts/python.exe -B tools/verify_workbench_ui.py
.venv/Scripts/python.exe -B tools/verify_round2_ui.py
.venv/Scripts/python.exe -B tools/verify_flagship_ui.py
.venv/Scripts/python.exe -B tools/verify_product_upgrade_ui.py
.venv/Scripts/python.exe -B tools/verify_product_visual.py
.venv/Scripts/python.exe -B tools/verify_workspace_races.py
.venv/Scripts/python.exe -B tools/windows_desktop/verify_quality.py
```

端到端冻结评测（确定性臂不调用模型；模型臂需要凭据）：

```powershell
.venv/Scripts/python.exe -B tools/evaluate_end_to_end.py --arm deterministic --cohort all --output evidence/e2e_deterministic_all_validation.json
.venv/Scripts/python.exe -B tools/evaluate_end_to_end.py --arm semantic --cohort all --output evidence/e2e_semantic_all_validation.json
.venv/Scripts/python.exe -B tools/evaluate_end_to_end.py --arm panel --cohort all --output evidence/e2e_panel_all_validation.json
```

新增测试采用 unittest。完整回归需在开发仓库安装应用和编排两个环境，浏览器验收禁用真实模型入口。在解压包的 `核查记录/本轮验收.json` 可查看本次测试数量，在 `核查记录/portable.json` 可查看便携运行时的实测结果。开发仓库的 `evidence/release` 保留了 11 月发布记录。

清理工具另有 5 项用例，可运行 `python -m unittest discover -s tools/tests -p test_cleanup_release.py -v`。在 `demo` 目录运行 `.\tools\cleanup_release.ps1` 可预览清理范围。开发阶段使用 `.\tools\cleanup_release.ps1 -Apply -SkipReleaseReport` 清理构建产物、缓存及运行日志，清单输出到控制台，正式发布记录得以保留。

`evidence/v5_history`为初赛继承证据；其375/83为历史工程数量，不能替代本版回归。历史反证新集正例完整引用6/6，负例未判补足4/6（细类3/6），仍有误补足1与引文拒收1；这些失败未被修饰或覆盖。本版没有重新宣称模型准确率提高，没有独立专家评阅或真实用户收益数据。

## 运行与恢复边界

实际使用安装包中的SwarmFlow引擎、`map_parallel`、`human`、阶段事件和journal/WAL；源码及运行证据说明见`docs/workswarm-integration.md`。宿主把真实中止等待转成可恢复任务状态；宿主事件与框架原生事件分别标注，不能宣称所有SDK异常均可恢复。

人工回应只恢复对应轮次；重复回应、无效材料或被篡改的记录拒绝执行。材料、规则及日志的哈希用于内部一致性，不是外部签名；能够任意修改本机程序的人仍可改变程序行为。

Windows 便携版将任务和会话保存在 `%LOCALAPPDATA%\LunHeng\workbench`，同包 `runtime` 目录提供离线运行所需依赖。源码采用 Apache-2.0 许可，公开论文及模板保留来源署名。开发仓库中的材料重建脚本另需 Office、Chrome 等工具。

重建提交材料时，使用单独的材料环境安装`requirements-materials.txt`，并准备 Windows PowerPoint、PowerShell 及 PATH 中的`ffmpeg`/`ffprobe`。录屏工具会先验证 WAV、H.264/AAC 与音频滤镜能力；编码成功后才替换正式视频，失败时保留原视频及本次录制记录。

开发仓库中可运行 `python -m unittest discover -s tools/tests -p test_release_package.py -v` 检查材料与事实哈希、交付目录映射及 V5 历史记录边界。发布工具回归单独计数。重建本轮答辩和技术文档需要开发仓库中的模板、录屏和已归档的验收记录。
