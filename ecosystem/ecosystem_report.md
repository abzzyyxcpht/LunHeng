# openJiuwen 生态使用与贡献说明

## 一、生态使用情况

### 1.1 实际使用的能力

| 能力 | 固定版本 | 核心业务作用 | 可核验位置 |
| --- | --- | --- | --- |
| openJiuwen Core Workflow | 0.1.19.post2 | 五类确定性角色并行核查与汇总 | `prototype/jiuwen_adapter.py` |
| WorkSwarm / SwarmFlow | 0.2.7 / Core 0.1.19 | map_parallel、human、journal/WAL、修订恢复 | `prototype/swarmflow/lunheng_review_flow.py` |
| FastMCP / MCP | 3.4.9 / 1.30.0 | 六个标准核查工具，供外部 Agent 调用 | `prototype/mcp_service.py` |
| 桌面轻量 MCP | 当前源码 | 无 FastMCP 桌面运行时的同一规则入口 | `prototype/desktop_integrations.py` |

### 1.2 调用链路

用户材料进入统一文档结构后，Core 工作流或 SwarmFlow 调用同一规则内核。SwarmFlow 在作者补证处真实暂停，重启后恢复原任务并定向复核。外部 Agent 通过 MCP 得到与直接调用一致的结构化结果，而不是预设演示数据。

`prototype/tests/test_real_source_workflows.py` 对真实 QASPER 多文件工程实测上述链路；模型调用为 0。`evidence/real_sources/asset_verification.json` 另记录独立消费目录中的 CLI 和两种 MCP 调用。

### 1.3 使用生态能力的实际效果

Core 提供既有图执行和会话能力，SwarmFlow 提供原生人工等待与恢复，团队无需另写一套伪暂停器。两套 Core 版本按官方依赖隔离，未把未接入的长期记忆、检索或 Agent Studio 写成已使用。

## 二、生态贡献情况

### 2.1 候选 Skill：research-source-audit

位置：`ecosystem/research-source-audit/`。

资产包含根级 SKILL.md、PNG 图标、Apache-2.0 许可、输入输出说明、评测边界、最小合成示例和真实 QASPER 工程入口。第三方不需要桌面 UI 或模型凭据，可通过公开仓库的 CLI/MCP 独立复用。

真实自检结果：CLI 缺陷退出码 1，修复关闭 1 项，审计校验通过；FastMCP 和桌面 MCP 均先拒绝非法输入，再返回与直接规则调用一致的结果。证据为 `evidence/real_sources/asset_verification.json`。

**Agentic Hub 状态：尚未发布。** 当前没有可核验的 Hub URL。发布页已实际查看，要求根级 SKILL.md 与 PNG，平台生成 plugin.yaml 并打包；本地没有猜写未知元数据。

### 2.2 上游 issue / PR

**当前未提交。** 对官方 agent-core develop `b9e172dcbb6529280b9c515673f98cae183d9c2f` 的实际导入探针表明，未安装 chromadb 时 `openjiuwen.core.retrieval` 可正常导入，既有旧版问题在当前代码上未复现，因此没有为填表制造 issue 或 PR。

### 2.3 使用说明与调用示例

在个人公开仓库的 `demo` 目录安装依赖后，可运行独立资产自检：

```powershell
python ecosystem/research-source-audit/scripts/verify_asset.py --repo <仓库>/demo --output verification.json
```

该命令在独立消费目录中真实执行 CLI、FastMCP 和桌面 MCP。外部 Agent 也可启动 `tools/serve_mcp.py`，调用 `lunheng_check_numeric_consistency` 等六个工具；输入为完整稿件 JSON，输出为结构化规则结果。输入输出 schema 与最小示例见资产内的 `SKILL.md` 和 `examples/README.md`。

### 2.4 复用价值与限制

该 Skill 可服务其他科研写作、实验报告、数据审计和 CI 项目，不依赖论衡桌面界面。它不判断科学创新性，不替代同行评审，不把合成 AuditProbe 指标当成自然缺陷检出率。真实论文发现仍需作者或专家核对。

## 三、真实源稿证据

8 篇开放许可真实工程分开发组和冻结组。开发组从首次 3/4 导入提升到 4/4，最终按 v2 协议复测；冻结组保留 v1 协议的 4/4 导入、探针定位、检出、修复关闭和确定性检查结果，未重新执行为 v2，两组不作同协议横向对比。模型调用为 0。CASIMIR 原稿一项 large/small 规模歧义经工程复核为疑似规则误报，已单独披露，未根据冻结结果现场调参。

正式个人源码仓库：https://github.com/abzzyyxcpht/LunHeng。该地址在正式打包前必须通过公开读取检查。候选 Skill 的源码、说明文档和调用示例均位于该仓库，未发布的 Agentic Hub 与上游 issue/PR 不以本地路径代替外部链接。
