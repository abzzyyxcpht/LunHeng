# 论衡 LunHeng

科研作者投稿前自查 Agent 工作台，由不爱吃冻梨队开发，参加首届 openJiuwen 智能体创新大赛。

论衡先复算确定性事实，再让作者依据真实证据处理工单。模型只提供候选解释与修订建议，不能替代作者确认。稿件导入、来源映射、核查、修订、定向复核、审计链和报告导出构成完整闭环。

## 公开地址

https://github.com/abzzyyxcpht/LunHeng

## Windows 快速启动

要求 Windows 10/11 x64、Python 3.11–3.13 和 Windows PowerShell。首次安装依赖需要联网；核心核查与作者复核不需要模型凭据。

```powershell
git clone https://github.com/abzzyyxcpht/LunHeng.git
cd LunHeng/demo
./setup.ps1
./start.ps1
```

浏览器打开 `http://127.0.0.1:8770`。安装脚本创建两个隔离环境：应用 `.venv` 使用 openjiuwen 0.1.19.post2，编排 `.workswarm-venv` 使用 workswarm 0.2.7 / openjiuwen 0.1.19，不要混装。

## 两个核心场景

1. **真实源稿修订**：在桌面首页选择“真实源稿”，或导入 `demo/prototype/data/real_sources/dev/2105-03011/mutated.zip`。运行核查并定位正文与表格证据，再导入同目录 `repaired.zip` 提交复核，查看目标工单关闭和两版报告。
2. **独立 Agent 调用**：按 `demo/ecosystem/research-source-audit/SKILL.md` 使用 CLI/MCP。可在 `demo` 目录运行：

```powershell
python ecosystem/research-source-audit/scripts/verify_asset.py --repo <当前仓库>/demo --output verification.json
```

该自检真实执行 CLI、FastMCP 和桌面 MCP，不需要桌面 UI 或模型凭据。

## 仓库结构

- `demo/prototype/`：核查内核、openJiuwen 工作流、桌面/Web、CLI、MCP 与报告。
- `demo/tools/`：构建、评测、验证与正式材料组装工具。
- `demo/ecosystem/research-source-audit/`：可独立复用的 Skill、示例和自检。
- `docs/`：架构、核心技术、部署与 readiness 说明。
- `ecosystem/ecosystem_report.md`：openJiuwen 实际接入和外部贡献状态。
- `presentation/`：12 页答辩 PPTX/PDF。
- `demo/demo_video.mp4`：1920×1080 实机演示，含语音解说。

## 验证

在 `demo` 目录完成依赖安装后执行：

```powershell
.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s prototype/tests -p "test_*.py"
.venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tools/tests -p "test_*.py"
```

当前提交口径：后端 767 项、工具 116 项、浏览器九组 177 项通过；最终 EXE 长测 1801.403 秒、707 轮、双评委、0 错误。详细边界见 `docs/technical_solution.md`。

## 功能边界与许可

扫描件 OCR、通用 PDF 表格理解、复杂统计推断和科学创新性判断不在当前范围。合成 AuditProbe 指标不代表自然缺陷检出率，真实论文发现仍需作者或专家核对。

源码采用 Apache-2.0，第三方组件、公开论文署名和许可见 `THIRD_PARTY.md` 及数据目录中的 `ATTRIBUTION.md`。Agentic Hub 与上游 issue/PR 的当前状态以 `ecosystem/ecosystem_report.md` 为准，不以本地路径冒充外部贡献链接。
