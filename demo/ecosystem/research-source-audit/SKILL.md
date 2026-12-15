---
name: research-source-audit
version: 2.0.0
description: 安全读取单文件或多文件 LaTeX 科研源稿，复算实验事实并核对正文、表格和逐行记录中的数值一致性（v2.0.0 / LunHeng V7 兼容）。适用于投稿前证据核查、修订复核、CLI/CI 和 MCP 工具调用；不替代同行评审，不判断论文是否应录用。
---

# Research Source Audit v2.0.0 / 科研源稿证据核查（LunHeng V7 兼容）

## 何时使用

- 作者需要比较同一方法、指标和数据划分在正文与表格中的数值。
- 作者需要复算二分类准确率、混淆矩阵或训练/测试 ID 交集。
- 修订后需要确认哪张规则工单真正关闭，并保留两版证据。

不要用于扫描 PDF/OCR、通用 PDF 表格还原、复杂统计推断、公式理解或科学创新性判断。模型意见和规则工单必须分开；任何输出都需要作者复核。

## 准备公开入口

需要 Python 3.11–3.13。公开源码仓库地址：`https://github.com/abzzyyxcpht/LunHeng`。

```bash
git clone https://github.com/abzzyyxcpht/LunHeng.git lunheng
cd lunheng/demo
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt  # Windows
# Linux/macOS 使用 ./.venv/bin/python -m pip install -r requirements.txt
```

后续命令中的 `python` 应使用该环境的解释器。WorkSwarm 不是本 Skill 的 CLI/MCP 调用依赖。

## 任务流程

1. 确认输入为 `.tex` 或安全 LaTeX `.zip` 工程。ZIP 只读内存，跟随 `\input`、`\include`、`\subfile`；不编译、不执行 TeX。
2. 运行初审，保留工单、逐字引文、来源文件、文件哈希、行范围和单元格位置。
3. 将 `confirmed` 与 `unverified` 分开呈现。无法读出的数字不得当成“已验证”。
4. 收到修订稿后运行 `recheck`；只有材料变化支持时才关闭工单。口头解释不关闭。
5. 导出审计 JSON 或作者报告，并用 `verify` 重算内部哈希链。

## CLI 调用

从 `demo` 目录执行：

```bash
python -m prototype.cli check paper.zip --audit before.json --no-git
python -m prototype.cli recheck repaired.zip --previous before.json --response "说明实际修改" --audit after.json --no-git
python -m prototype.cli verify after.json
python -m prototype.cli report after.json --html author.html
```

`check` 有已确认工单时退出码为 1，输入不可用时为 2，无已确认工单时为 0。审计输出默认不覆盖已有文件；只有调用方明确选择时才使用 `--force`。

## MCP 调用

启动真实 FastMCP stdio 服务：

```bash
python tools/serve_mcp.py
```

工具 `lunheng_check_numeric_consistency` 接受 `{"input": <完整稿件 JSON>}`。其他工具覆盖数据完整性、统计、结论范围、引文登记与事实复算。返回与 `prototype.engine.audit_role` 或 `compute_facts` 的直接结果一致；非法输入返回错误后，服务仍可继续处理正常请求。

桌面成品另有依赖更少的 stdio MCP 实现，公开入口是 `prototype/desktop_integrations.py --mcp`。两种实现使用同一规则内核。

## 示例与自检

- `examples/auditprobe-defect.zip`：真实引擎可检出的合成正文/表格冲突。
- `examples/auditprobe-repaired.zip`：同一工程的探针修复版。
- `prototype/data/real_sources/dev/2105-03011/`：公开仓库内的 QASPER 真实多文件工程及明确标注的合成探针版本。

在任意独立消费目录运行：

```bash
python <资产目录>/scripts/verify_asset.py --repo <公开仓库>/demo --output verification.json
```

该命令真实执行 CLI 初审、修订、审计校验，以及 FastMCP 和桌面 MCP 的非法输入与正常调用。它不需要桌面窗口或模型凭据。

## 边界

- 哈希只证明包内一致性，不是签名、可信时间戳或第三方存证。
- AuditProbe 指标只描述真实工程副本中的合成探针，不是自然缺陷检出率。
- 当前规则可能遗漏 `large test` / `small test` 等规模修饰；冻结语料中已保留一例疑似误报及工程复核说明。
- 真实论文原版叫“未修改对照”，不叫“专家确认正确”。没有真实作者收益或独立专家质量结论。
- **V7 单一职责与安全协同（v2.0.0）**：本 Skill 专注轨道 A 确定性 LaTeX/CSV 源稿证据核查，绝不吸纳多模态 OCR 或外部文献抓取逻辑；与 `verbatim-evidence-rail-plugin` v2.0.0 配合使用时，图像/OCR 读数（`image_estimated_value`）严禁覆盖或关闭本 Skill 产出的确定性工单。
