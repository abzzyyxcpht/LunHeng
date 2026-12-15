# 论衡（LunHeng）× openJiuwen Agentic Hub 生态资产矩阵（v2.0.0 / LunHeng V7）

本目录沉淀了论衡（LunHeng）在深度集成 `openjiuwen`（`agent-core`）与 `WorkSwarm`（`SwarmFlow`）过程中抽象出的 **6 类全满贯零 UI 依赖、单一职责、跨领域可复用生态资产**（完整覆盖官方指南中 `Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team` 全部六大资产类别），全部升级至 **v2.0.0（LunHeng V7 兼容）** 并符合 openJiuwen Agentic Hub 发布规范（根级 `SKILL.md` + `icon.png` + `LICENSE` + 独立离线自检脚本 + 就绪打包 ZIP）：

| 资产目录 | 资产类型 | 版本 | V7 核心升级与跨领域复用价值 | 独立离线自检证据 |
| --- | --- | --- | --- | --- |
| [`research-source-audit/`](research-source-audit/SKILL.md) | **Skill（技能）** | `2.0.0` | 单/多文件 LaTeX 安全静态解析 + 确定性数值复算 + CLI/FastMCP/Native MCP 调用（V7 轨道 A 不可被 OCR 覆盖边界） | `demo/evidence/ecosystem/skill_verification.json` |
| [`verbatim-evidence-rail-plugin/`](verbatim-evidence-rail-plugin/SKILL.md) | **Plugin（插件）** | `2.0.0` | 继承原生 `openjiuwen.core.single_agent.rail.AgentRail` 的逐字证据护栏 + **V7 多模态图表主张与 OCR 不可信溯源护栏**（`audit_figure_claim_grounding` / `image_estimated_value`） | `demo/evidence/ecosystem/plugin_verification.json` |
| [`evidence-gated-review-swarm/`](evidence-gated-review-swarm/SKILL.md) | **SwarmSkill（蜂群技能）** | `2.0.0` | 基于 `WorkSwarm SwarmFlow` 的通用五阶段双轨编排模板（`map_parallel` + `parallel/agent` + 逐字闸门 + `verify()` 一票否决 + `human()` WAL 零重复恢复），已通过法务云服务 MSA 合同跨领域实测 | `demo/evidence/ecosystem/swarmskill_verification.json` |
| [`academic-citation-connector/`](academic-citation-connector/SKILL.md) | **Connector（连接器）** | `2.0.0` | Crossref DOI / arXiv Atom / OpenAlex 零幻觉元信息核验连接器 + **V7 五级访问权限分类**（`open_fulltext / user_authorized_fulltext / abstract_only / metadata_only / restricted_access`）与 **付费墙零绕过/防 SSRF 护栏** | `demo/evidence/ecosystem/connector_verification.json` |
| [`scientific-reproducibility-expert/`](scientific-reproducibility-expert/SKILL.md) | **Expert（单领域专家）** | `2.0.0` | 有理数精确混淆矩阵复算、样本守恒与子集限定词消歧 + **V7 8 维度可复现缺口清单与 4 级统计核验边界**（`directly_recomputable / requires_raw_data / consistency_check_only / requires_biostatistician_review`），导出 4 个原生 `LocalFunction` | `demo/evidence/ecosystem/expert_verification.json` |
| [`research-audit-expert-team/`](research-audit-expert-team/SKILL.md) | **Expert Team（专家团）** | `2.0.0` | 5 名确定性计算审查员 + 4 名并行盲审语义专家双轨专家团定义、JSON Schema、V7 安全边界声明与一票否决仲裁协议 | `demo/evidence/ecosystem/expert_team_verification.json` |

## 一键重新打包与干净环境验真

从仓库根目录执行：

```powershell
demo\.venv\Scripts\python.exe -B -X utf8 demo\tools\verify_all_ecosystem_clean.py --repack
```

或从 `demo/` 目录分别运行全部 6 项独立离线自检：

```powershell
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-source-audit\scripts\verify_asset.py --repo $PWD --output evidence\ecosystem\skill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\verbatim-evidence-rail-plugin\scripts\verify_plugin.py --output evidence\ecosystem\plugin_verification.json
.\.workswarm-venv\Scripts\python.exe -B -X utf8 ecosystem\evidence-gated-review-swarm\scripts\verify_swarmskill.py --output evidence\ecosystem\swarmskill_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\academic-citation-connector\scripts\verify_connector.py --output evidence\ecosystem\connector_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\scientific-reproducibility-expert\scripts\verify_expert.py --output evidence\ecosystem\expert_verification.json
.\.venv\Scripts\python.exe -B -X utf8 ecosystem\research-audit-expert-team\scripts\verify_expert_team.py --output evidence\ecosystem\expert_team_verification.json
```

就绪的 6 份 Agentic Hub 标准上传包位于 `demo/evidence/ecosystem/hub_packages/`；逐项上传状态与诚实边界请见 [`HUB_PUBLISH_CHECKLIST.md`](HUB_PUBLISH_CHECKLIST.md)。

公开源码仓：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
