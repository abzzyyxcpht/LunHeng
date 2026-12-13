# 论衡（LunHeng）× openJiuwen Agentic Hub 生态资产矩阵

本目录沉淀了论衡（LunHeng）在深度集成 `openjiuwen`（`agent-core`）与 `WorkSwarm`（`SwarmFlow`）过程中抽象出的 **6 类全满贯零 UI 依赖、跨领域可复用生态资产**（完整覆盖官方指南中 `Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team` 全部六大资产类别），全部符合 openJiuwen Agentic Hub 发布规范（根级 `SKILL.md` + `icon.png` + `LICENSE` + 独立离线自检脚本 + 就绪打包 ZIP）：

| 资产目录 | 资产类型 | 通用能力与跨领域复用价值 | 独立离线自检证据 |
| --- | --- | --- | --- |
| [`research-source-audit/`](research-source-audit/SKILL.md) | **Skill（技能）** | 单/多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI/FastMCP/Native MCP 调用 | `demo/evidence/ecosystem/skill_verification.json` |
| [`verbatim-evidence-rail-plugin/`](verbatim-evidence-rail-plugin/SKILL.md) | **Plugin（插件）** | 继承原生 `openjiuwen.core.single_agent.rail.AgentRail` 的逐字证据护栏：拦截 `span_unbound` 引文幻觉、工具白名单、预算熔断、密钥脱敏与权限边界守护 | `demo/evidence/ecosystem/plugin_verification.json` |
| [`evidence-gated-review-swarm/`](evidence-gated-review-swarm/SKILL.md) | **SwarmSkill（蜂群技能）** | 基于 `WorkSwarm SwarmFlow` 的通用五阶段双轨编排模板（`map_parallel` + `parallel/agent` + 逐字闸门 + `verify()` 一票否决 + `human()` WAL 零重复恢复），已通过法务云服务 MSA 合同跨领域实测 | `demo/evidence/ecosystem/swarmskill_verification.json` |
| [`academic-citation-connector/`](academic-citation-connector/SKILL.md) | **Connector（连接器）** | 面向 Crossref DOI 与 arXiv Atom API 的零幻觉学术文献元信息核验连接器：只读白名单抗 SSRF、标题/作者/年份交叉比对、诚实标注 `full_text_status=unverified`、原生导出 `openjiuwen.core.foundation.tool.LocalFunction`（已接入主调查员第 7 工具） | `demo/evidence/ecosystem/connector_verification.json` |
| [`scientific-reproducibility-expert/`](scientific-reproducibility-expert/SKILL.md) | **Expert（单领域专家）** | 科研可复现性审查专家：有理数精确混淆矩阵与指标复算、训练/测试样本守恒与泄漏检查、成对子集限定词消歧（解决 CASIMIR `large/small` 误报），原生导出 3 个 `LocalFunction` 与完整专家配置 | `demo/evidence/ecosystem/expert_verification.json` |
| [`research-audit-expert-team/`](research-audit-expert-team/SKILL.md) | **Expert Team（专家团）** | 5 名确定性计算审查员 + 4 名并行盲审语义专家双轨专家团定义、JSON Schema 与一票否决仲裁协议 | `demo/evidence/ecosystem/expert_team_verification.json` |

## 一键运行全部 6 项生态资产离线自检

从 `demo/` 目录执行：

```powershell
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-source-audit\scripts\verify_asset.py --repo $PWD --output evidence\ecosystem\skill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\verbatim-evidence-rail-plugin\scripts\verify_plugin.py --output evidence\ecosystem\plugin_verification.json
.\.workswarm-venv\Scripts\python.exe -B -X utf8 ecosystem\evidence-gated-review-swarm\scripts\verify_swarmskill.py --output evidence\ecosystem\swarmskill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\academic-citation-connector\scripts\verify_connector.py --output evidence\ecosystem\connector_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\scientific-reproducibility-expert\scripts\verify_expert.py --output evidence\ecosystem\expert_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-audit-expert-team\scripts\verify_expert_team.py --output evidence\ecosystem\expert_team_verification.json
```

就绪的 6 份 Agentic Hub 标准上传包位于 `demo/evidence/ecosystem/hub_packages/`。

公开源码仓：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
