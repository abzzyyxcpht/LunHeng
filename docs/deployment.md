# 论衡部署与使用说明

## 1. 环境要求

- 当前完整验收环境为 Windows 10/11 x64；安装与启动使用 Windows PowerShell。
- 源码运行需要 Python 3.11–3.13，本轮实测为 3.13.9。
- `setup.ps1` 和 `start.ps1` 使用 `.venv/Scripts/python.exe`，本材料不提供 Linux/macOS 一键安装承诺。
- 首次安装依赖需要联网。核心规则、真实源稿核查和作者复核不需要模型凭据。

个人公开源码仓库：https://github.com/abzzyyxcpht/LunHeng。

## 2. 从源码启动

```powershell
git clone https://github.com/abzzyyxcpht/LunHeng
cd <克隆目录>/demo
./setup.ps1
./start.ps1
```

浏览器打开 `http://127.0.0.1:8770`。安装脚本创建两个隔离环境：应用 `.venv` 使用 openjiuwen 0.1.19.post2，编排 `.workswarm-venv` 使用 workswarm 0.2.7 / openjiuwen 0.1.19。不要混装两个 Core 版本。

只运行基础规则可使用：

```powershell
python quickstart.py
```

## 3. Windows 桌面成品

构建产物为 `论衡-Windows-x64-免安装.zip` 和 `论衡安装程序.exe`。免安装版须完整解压，再双击 `论衡.exe`；安装版提供当前用户中文安装向导。正式发布时这些本地部署附件通过个人仓库 Release 或单独附件提供，不把项目源码 ZIP 夹带进官方材料包。

## 4. 两个核心场景

### 场景 A：真实源稿核查与修订

1. 桌面首页选择“真实源稿”，或在 Web/CLI 导入 `prototype/data/real_sources/dev/2105-03011/mutated.zip`。
2. 运行核查，打开 AuditProbe 工单，核对正文和表格各自的真实文件、行和单元格。
3. 导入同目录 `repaired.zip`，填写“修复合成探针”，提交复核。
4. 查看目标工单关闭、其他待核实事项和两版报告。

该工程是开放许可 QASPER 源稿加明确合成探针；探针不是原论文主张。

### 场景 B：独立 Agent 使用 Skill/MCP

按 `ecosystem/research-source-audit/SKILL.md` 安装公开入口。启动 `tools/serve_mcp.py`，用 `lunheng_check_numeric_consistency` 提交完整稿件 JSON。可在独立目录运行：

```powershell
python ecosystem/research-source-audit/scripts/verify_asset.py --repo <仓库>/demo --output verification.json
```

该自检真实运行 CLI、FastMCP 和桌面 MCP，并验证非法输入后服务继续可用。

## 5. 示例数据与许可

示例包括 Word、LaTeX、Markdown+CSV、结构化 JSON、公开 PDF 和 8 篇开放许可真实源工程。所有合成数据均标明合成；公开论文署名与许可见 `THIRD_PARTY.md`、`prototype/data/public_papers/ATTRIBUTION.md` 和 `prototype/data/real_sources/ATTRIBUTION.md`。

## 6. 可选在线能力

模型配置使用 `tools/configure_model.ps1` 或文档规定的环境变量。当前只实测 MiniMax Anthropic 兼容协议，不宣称任意 OpenAI 兼容服务可用。模型、Crossref 和外部检索均需用户明确授权；不要把凭据写入仓库。

## 7. 验证与故障

```powershell
.venv/Scripts/python.exe -B tools/check_environment.py --require-workswarm
.venv/Scripts/python.exe -B -m unittest discover -s prototype/tests -p "test_*.py"
.venv/Scripts/python.exe -B -m unittest discover -s tools/tests -p "test_*.py"
```

无效文件、路径穿越、循环引用和损坏审计会返回明确错误，不应覆盖当前工作区。若 WorkSwarm 不可用，基础规则仍可使用，但作者任务不会伪装成框架成功。会话保存在本机用户目录；卸载桌面程序不会主动删除用户稿件和会话数据库。

## 8. 已知限制

扫描 PDF、通用 PDF 表格、复杂统计和科学创新性判断不在当前范围。模型候选不等于事实；哈希不是外部存证。本文所有指标仅对应所记录的工程、语料与本机环境。
