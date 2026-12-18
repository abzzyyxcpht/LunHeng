# 《论衡 LunHeng》V8.0.0-rc.1 — openJiuwen Agentic Hub 7 套生态资产上传指南

- **目标发布平台**：`https://agentichub.openjiuwen.com/`
- **本地资产包目录**：`release/V8-Round4/ecosystem_hub_packages/`（同步于根目录 `release/V8-Round4/ecosystem_hub_packages/`）
- **本地全量校验结论**：7/7 ZIP CRC 全通、元数据/许可证/依赖/示例/安全边界齐全、隔离沙箱执行全部 `exit=0`、0 密钥 / 0 本机路径 / 0 缓存残留（回执：[`../validation/v8-round4-ecosystem-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/validation/v8-round4-ecosystem-receipt.json)）
- **当前真实线上状态**：**全部 7 套均为 `Pending Manual Upload`（洁净环境测试完成，尚未登录平台上传，绝不冒充已发布）**

---

## 1. 六态生命周期严格标定与资产上传清单

> 状态枚举：`本地构建完成` → `洁净环境测试完成` → `已上传` → `审核中` → `审核通过` → `正式发布`。

| 顺序 | 资产名称 / ID | 资产类型 | 版本 | 本地 ZIP 路径 | SHA-256 | 主要用途 | 安装 / 调用方式 | 沙箱测试结果 | 审核状态 | 线上发布链接 |
|---:|---|---|---|---|---|---|---|---|---|---|
| 1 | `verbatim-evidence-rail-plugin` | **Plugin** (`AgentRail`) | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/verbatim-evidence-rail-plugin.zip` (`103,563 B`) | `1c5753c1841c3f6da8346577e88c86c23b7aefddcc00496f6386d4137147c5c2` | 零 UI 框架级 `AgentRail` 插件：逐字引文防幻觉、多模态估算值护栏、工具白名单、预算封顶与敏感信息脱敏 | `openjiuwen>=0.1.19`；入口 `verbatim_evidence_rail:VerbatimEvidenceRail` | **洁净环境测试完成** (`exit=0`, `inherits_openjiuwen_agent_rail=True`, `provider_calls=0`) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 2 | `research-source-audit` | **Skill** | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/research-source-audit.zip` (`99,400 B`) | `c5d6986201a508353b40b83260a4a166f042d150e0d4065745ef4ff5578645b3` | 无编译安全读取单/多文件 LaTeX 科研稿件，复算实验指标并核对正文/表格/记录一致性 | Python `>=3.11`；CLI / FastMCP / Native MCP 6 工具对等入口 | **洁净环境测试完成** (`exit=0`, CLI/FastMCP/Native MCP 100% 一致) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 3 | `scientific-quality-v2-skill` | **Skill** | `1.0.0` | `release/V8-Round4/ecosystem_hub_packages/scientific-quality-v2-skill.zip` (`101,330 B`) | `c1e0c6d90a26e47d1369a0a578fb394b0efaae04ece632de033eebce63ee2b2b` | 五大学科研究设计规则包、A/B/C 统计认识论分级与作者独占候选规则门禁 | Python `>=3.11`（纯 stdlib 核心，可选导出 3 个 `openjiuwen.LocalFunction`） | **洁净环境测试完成** (`exit=0`, 5 学科 + A/B/C + 3 `LocalFunction` 验通) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 4 | `evidence-gated-review-swarm` | **SwarmSkill** | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/evidence-gated-review-swarm.zip` (`99,402 B`) | `c81e3a4a280a58704336186b03b17ee5ec223ccf54fe29d84b8c5b654e4c4952` | WorkSwarm 通用双轨盲审蜂群模板：确定性基线 + 多角色并行 + 逐字证据闸门 + 一票否决 + WAL 人工暂停恢复 | `workswarm>=0.2.7`, `openjiuwen>=0.1.19`；入口 `swarmflow_template.py` | **洁净环境测试完成** (`exit=0`, WAL 恢复 `0` 重复调用) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 5 | `academic-citation-connector` | **Connector** | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/academic-citation-connector.zip` (`103,543 B`) | `038081d9ae370a2a311a4daf222d42fcd27bbc06537f7e13a1423873df13925e` | Crossref / arXiv / OpenAlex 标准化引文连接器：5 级访问权限分层、防 SSRF 与严禁绕过付费墙 | `openjiuwen>=0.1.19`；入口 `academic_citation_connector:AcademicCitationConnector` | **洁净环境测试完成** (`exit=0`, `external_network_calls=0`) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 6 | `scientific-reproducibility-expert` | **Expert** | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/scientific-reproducibility-expert.zip` (`111,653 B`) | `51a0cddcd8e4d7bc247ba676f4ed139d145bbdda3387089c74ff57e5b7a58a09` | 精确有理数混淆矩阵复算、半 ULP 舍入容差、数据集划分守恒与 8 维复现性专家 | `openjiuwen>=0.1.19`；入口 `reproducibility_expert:build_openjiuwen_expert_tools` | **洁净环境测试完成** (`exit=0`, 4 `LocalFunction` 验通) | **`Pending Manual Upload`** | *（待真实上传后填写）* |
| 7 | `research-audit-expert-team` | **Expert Team** | `2.0.0` | `release/V8-Round4/ecosystem_hub_packages/research-audit-expert-team.zip` (`95,264 B`) | `2e8882fce0d326185c1a9ac786d9b3f5ed3dab99c1dedbb942e219019bc38e2b` | Track A（5 名零幻觉确定性审计员）+ Track B（4 名盲审语义专家）一票否决双轨专家团 | `openjiuwen.agent_teams.workflow.engine.swarmflow` | **洁净环境测试完成** (`exit=0`, 一票否决与模型禁关规则工单验通) | **`Pending Manual Upload`** | *（待真实上传后填写）* |

---

## 2. 逐项合规要素复核（全部 7 套统一满足）

- **许可证**：全部随包内置完整 `LICENSE`（Apache-2.0）。
- **文档与契约**：全部内置 `SKILL.md`（及对应 `plugin.json` / `connector.json` / `expert.json` / `team.json` / `asset.json`），明确输入输出契约、权限边界、错误处理与已知限制。
- **可运行自检**：全部随包内置 `scripts/verify_*.py`，解压后零修改即可独立运行自验。
- **卫生与安全**：7/7 ZIP 均通过 CRC 完整性校验，0 密钥、0 开发者绝对路径、0 `__pycache__`、0 路径穿越。

---

## 3. 复赛截止前人工上传与群内催审操作步骤（截止 `2026-12-27 23:59`）

1. 本人登录 `https://agentichub.openjiuwen.com/`，按顺序 `1 → 7` 上传上述 7 份 ZIP（表单标题、简介、标签可直接复用 [`../V8_ROUND4_HUB_RELEASE_INDEX.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/V8_ROUND4_HUB_RELEASE_INDEX.md)）。
2. 每完成一项上传后，记录平台返回的 `asset_id` 与审核链接，并在官方赛事群内 `@钟智茵` 提交汇总审核请求（常规审核周期 1–3 天，便于在 12 月 28 日统计生态贡献分前完成入库）。
3. 上传完成后，将本表“审核状态”与“线上发布链接”按真实状态更新（已审核通过标“审核通过/正式发布”，审核中标“审核中”）。
