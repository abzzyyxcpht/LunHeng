# 《论衡 LunHeng》V8.0 Round 4 — openJiuwen Agentic Hub 7 套生态资产发布索引

- **发布目录**：`release/V8-Round4/ecosystem_hub_packages/`（共 **7** 个字节级一致且通过独立洁净沙盒实测的 ZIP 包）
- **自动化取证脚本**：`demo/tools/audit_v8_round4_ecosystem.py`
- **完整审计回执**：`release/V8-Round4/validation/v8-round4-ecosystem-receipt.json`
- **目标上架平台**：openJiuwen Agentic Hub — `https://agentichub.openjiuwen.com/`
- **当前线上发布状态**：**全部 7/7 项诚实标记为 `Pending Manual Upload`**（严禁自动代传或伪造已上架状态；须由团队登录 Agentic Hub 后按以下建议顺序手动上传）

---

## 一、7 套可复用生态资产总览（按建议上传顺序）

| 推荐上传顺序 | 资产 ID | 资产类型 | 版本 | 大小 (Bytes) | 完整 SHA-256（与 Round 3 字节一致） | 洁净沙盒自检结论（0 密钥 / 0 绝对路径 / 0 缓存残留） | 当前线上状态 |
|---:|---|---|---|---:|---|---|---|
| **1** | `verbatim-evidence-rail-plugin` | **Plugin** | `2.0.0` | 103,563 | `1c5753c1841c3f6da8346577e88c86c23b7aefddcc00496f6386d4137147c5c2` | `exit=0`, `ok=True`, `inherits_openjiuwen_agent_rail=True`, `provider_calls=0` | `Pending Manual Upload` |
| **2** | `research-source-audit` | **Skill** | `2.0.0` | 99,400 | `c5d6986201a508353b40b83260a4a166f042d150e0d4065745ef4ff5578645b3` | `exit=0`, `cli.verified=True`, `fastmcp.matches_direct=True`, `native_mcp.matches_direct=True`, `provider_calls=0` | `Pending Manual Upload` |
| **3** | `scientific-quality-v2-skill` | **Skill** | `1.0.0` | 101,330 | `c1e0c6d90a26e47d1369a0a578fb394b0efaae04ece632de033eebce63ee2b2b` | `exit=0`, `ok=True`, 5 学科 + A/B/C 统计 + 模型审批拦截 + 3 原生 `LocalFunction` 导出 | `Pending Manual Upload` |
| **4** | `evidence-gated-review-swarm` | **SwarmSkill** | `2.0.0` | 99,402 | `c81e3a4a280a58704336186b03b17ee5ec223ccf54fe29d84b8c5b654e4c4952` | `exit=0`, `ok=True`, `phase1_llm_calls=7`, `wal_resume_llm_calls=0`, `disputed_findings_preserved=1` | `Pending Manual Upload` |
| **5** | `academic-citation-connector` | **Connector** | `2.0.0` | 103,543 | `038081d9ae370a2a311a4daf222d42fcd27bbc06537f7e13a1423873df13925e` | `exit=0`, `ok=True`, `external_network_calls=0`（5 级权限 + 防 SSRF + 付费墙零绕过） | `Pending Manual Upload` |
| **6** | `scientific-reproducibility-expert` | **Expert** | `2.0.0` | 111,653 | `51a0cddcd8e4d7bc247ba676f4ed139d145bbdda3387089c74ff57e5b7a58a09` | `exit=0`, `ok=True`, `external_network_calls=0`（有理数混淆矩阵 + 划分守恒 + 8 维复现） | `Pending Manual Upload` |
| **7** | `research-audit-expert-team` | **Expert Team** | `2.0.0` | 95,264 | `2e8882fce0d326185c1a9ac786d9b3f5ed3dab99c1dedbb942e219019bc38e2b` | `exit=0`, `ok=True`, `track_a=5`, `track_b=4`, `one_vote_veto_enforced=True`, `llm_cannot_close_deterministic=True` | `Pending Manual Upload` |

---

## 二、逐资产能力、目标受众、依赖与安全边界明细

### 1. `verbatim-evidence-rail-plugin.zip`（Plugin · `v2.0.0`）
- **目标受众**：基于 `openjiuwen.core.single_agent.ReActAgent` / `ReActAgentEvolve` 构建高可信文档核查、法务合规、财报审计、科研预审智能体的开发者。
- **核心能力**：原生继承 `AgentRail`，在框架回调层拦截逐字引文幻觉（隔离 `span_unbound`）、执行多模态图表与 OCR 不可信溯源护栏（`image_estimated_value`）、工具白名单、步数预算上限、密钥脱敏与权限越界审计。
- **接口与依赖**：入口 `verbatim_evidence_rail:VerbatimEvidenceRail`；依赖 `openjiuwen>=0.1.19`；内置 `plugin.json`、`README.md`、`SKILL.md`、`examples/quickstart_openjiuwen.py`、`scripts/verify_plugin.py`、`LICENSE`（Apache-2.0）。
- **洁净沙盒验证**：`scripts/verify_plugin.py` 在剥离所有 API 凭据的隔离临时目录中退出码 `0`（`ok=True`, `inherits_openjiuwen_agent_rail=True`, `provider_calls=0`）。
- **安全边界与已知限制**：纯只读护栏，不改写原文、不自动关闭确定性规则工单、不替代人工或同行评审。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 2. `research-source-audit.zip`（Skill · `v2.0.0`）
- **目标受众**：科研作者、实验室负责人、期刊编辑部及需要 CLI / CI / MCP 自动化源稿一致性核查的开发者。
- **核心能力**：安全只读解析单/多文件 LaTeX 工程（不编译、不执行 TeX），确定性核对正文/表格/逐行实验记录数值一致性、复算准确率与混淆矩阵、追踪修订关闭状态并导出可哈希验真的审计包。
- **接口与依赖**：入口 `prototype.cli` / `FastMCP` / `Native stdio MCP`（6 工具 100% 对等）；依赖 `python>=3.11`（离线核心；可选 `openjiuwen>=0.1.19` / `fastmcp`）；内置 `SKILL.md`、`references/`、`examples/auditprobe-{defect,repaired}.zip`、`scripts/verify_asset.py`、`LICENSE`。
- **洁净沙盒验证**：`scripts/verify_asset.py` 退出码 `0`（`cli.verified=True`, `defect_exit_code=1`, `closed=1`, `fastmcp.matches_direct=True`, `native_mcp.matches_direct=True`, `provider_calls=0`）。
- **安全边界与已知限制**：不用于扫描 PDF OCR 还原、不作科研创新性或录用/拒稿判断；口头回复绝不关闭确定性工单。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 3. `scientific-quality-v2-skill.zip`（Skill · `v1.0.0` · V8 新增）
- **目标受众**：跨学科科研团队及需要研究类型感知核查与候选规则治理的 openJiuwen Agent 构建者。
- **核心能力**：覆盖 5 大学科（生物医学、临床医学、工程/计算机、物理/化学/材料、社会/心理学）研究类型自适应规则包、A/B/C 三级统计认识论边界分类，以及作者独占的候选规则审批与回归测试门禁。
- **接口与依赖**：入口 `scientific_quality_v2_skill:run_quality_v2_audit` 与 `build_openjiuwen_skill_tools`（导出 3 个原生 `LocalFunction`）；纯 Python 3.11+ 标准库核心（可选 `openjiuwen>=0.1.19`）；内置 `asset.json`、`SKILL.md`、`scripts/verify_skill.py`、`LICENSE`。
- **洁净沙盒验证**：`scripts/verify_skill.py` 退出码 `0`（`disciplines_verified=5`, `abc_all_classes_verified=True`, `model_approval_blocked=True`, `author_approval_after_regression=True`, `openjiuwen_local_function_export_verified=True`）。
- **安全边界与已知限制**：不适用条款标为 `not_applicable` 且绝不扣分；无原始数据时绝不宣称完成统计复算；严禁模型自批候选规则。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 4. `evidence-gated-review-swarm.zip`（SwarmSkill · `v2.0.0`）
- **目标受众**：使用 openJiuwen WorkSwarm 构建高风险文档多智能体审查流水线（科研审稿、法务合同、财报底稿、安全代码审计）的工程团队。
- **核心能力**：领域无关五阶段双轨 `SwarmFlow` 模板——`map_parallel` 确定性扫描 + `parallel/agent` 并行盲审 + 逐字证据闸门 + `verify()` 一票否决保留异议 + `human()` WAL 暂停恢复与 `BudgetLedger` 熔断。
- **接口与依赖**：入口 `swarmflow_template.py`；依赖 `workswarm>=0.2.7`, `openjiuwen>=0.1.19`；内置 `SKILL.md`、`examples/contract_audit_sample.json`、`scripts/verify_swarmskill.py`、`LICENSE`。
- **洁净沙盒验证**：在 `.workswarm-venv` 隔离沙盒中以法务 MSA 合同样本实跑 `scripts/verify_swarmskill.py` 退出码 `0`（`phase1_llm_calls=7`, `wal_resume_llm_calls=0`, `verified_findings=1`, `disputed_findings_preserved=1`）。
- **安全边界与已知限制**：WAL 恢复严禁重复模型调用；任一复核者投 `fail` 必保留完整反证，禁止多数决吞没异议。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 5. `academic-citation-connector.zip`（Connector · `v2.0.0`）
- **目标受众**：科研文献核查、基金申报书审核、专利现有技术比对与知识库引文治理智能体开发者。
- **核心能力**：统一封装 Crossref DOI、arXiv Atom 与 OpenAlex 元数据核查，支持注入离线 `transport`、5 级访问权限分类（`open_fulltext` 至 `restricted_access`）、SHA-256 元数据摘要、字段级比对与一键导出原生 `LocalFunction`。
- **接口与依赖**：入口 `academic_citation_connector:AcademicCitationConnector`；依赖 `openjiuwen>=0.1.19`；内置 `connector.json`、`README.md`、`SKILL.md`、`examples/quickstart_openjiuwen.py`、`scripts/verify_connector.py`、`LICENSE`。
- **洁净沙盒验证**：`scripts/verify_connector.py` 退出码 `0`（`ok=True`, `external_network_calls=0`）。
- **安全边界与已知限制**：严格正则规范化 DOI/arXiv ID，阻断 SSRF / 内网元数据 IP / 3xx 重定向与付费墙绕过；强制区分“元数据存在”与“全文支持论点”。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 6. `scientific-reproducibility-expert.zip`（Expert · `v2.0.0`）
- **目标受众**：实证科研预审、ML 基准评测、临床队列统计复核团队与 openJiuwen Expert 集成方。
- **核心能力**：基于 `fractions.Fraction` 的精确有理数混淆矩阵复算与半末位舍入区间审计、数据划分守恒与重叠检测、子集限定词口径消歧护栏、V7 8 维度可复现缺口清单及 4 级统计核验边界分类。
- **接口与依赖**：入口 `reproducibility_expert:build_openjiuwen_expert_tools`（导出 4 个原生 `LocalFunction`）与 `get_expert_profile`；依赖 `openjiuwen>=0.1.19`；内置 `expert.json`、`README.md`、`SKILL.md`、`examples/quickstart_openjiuwen.py`、`scripts/verify_expert.py`、`LICENSE`。
- **洁净沙盒验证**：`scripts/verify_expert.py` 退出码 `0`（`ok=True`, `external_network_calls=0`）。
- **安全边界与已知限制**：100% 离线零密钥运行，保护未发表手稿数据不出本地；拒绝浮点近似口算与无原始数据的过度推断。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

### 7. `research-audit-expert-team.zip`（Expert Team · `v2.0.0`）
- **目标受众**：需要端到端科研论文双轨预审编排模板的高校课题组、期刊编辑部与蜂群应用开发者。
- **核心能力**：5 名轨道 A 确定性事实基线审查员（`data`/`statistics`/`scope`/`references`/`ledger`）+ 4 名轨道 B 并行盲审语义专家（`methodology`/`statistics`/`domain_scope`/`reproducibility`），严格执行盲审隔离、逐字证据闸门与一票否决交叉质询。
- **接口与依赖**：配置契约 `team.json` + `schemas/blind_review.schema.json`；编排引擎 `openjiuwen.agent_teams.workflow.engine.swarmflow`；内置 `SKILL.md`、`scripts/verify_expert_team.py`、`LICENSE`。
- **洁净沙盒验证**：`scripts/verify_expert_team.py` 退出码 `0`（`ok=True`, `track_a_specialists=5`, `track_b_specialists=4`, `verbatim_gate_required=True`, `one_vote_veto_enforced=True`, `llm_cannot_close_deterministic=True`）。
- **安全边界与已知限制**：诚实披露单模型多角色≠4 名独立人类审稿人；轨道 B 语义专家绝无权限自动关闭轨道 A 确定性工单。
- **线上状态**：`Pending Manual Upload` → `https://agentichub.openjiuwen.com/`

---

## 三、人工上架前核验清单（Agentic Hub 手动上传流程）

1. 登录 openJiuwen Agentic Hub：`https://agentichub.openjiuwen.com/`。
2. 逐一从 `release/V8-Round4/ecosystem_hub_packages/` 选取上述 7 个 ZIP 包，核对本地文件 SHA-256 与上表完全一致。
3. 按推荐顺序 **1 → 7** 上传并填写对应资产类型（`Plugin` / `Skill` / `SwarmSkill` / `Connector` / `Expert` / `Expert Team`）与版本号（`v2.0.0` × 6、`v1.0.0` × 1）。
4. 上传通过后，在后续版本变更日志中记录实际 Hub 页面 URL 与上架时间（本 Round 4 交付阶段严格保持 `Pending Manual Upload`，不伪造线上状态）。
