# openJiuwen Agentic Hub 发布核查清单（LunHeng V7 · v2.0.0）

> **诚实状态声明**：以下 6 项零 UI 依赖生态资产均已升级至 `v2.0.0`（LunHeng V7 兼容），已完成标准化 ZIP 打包与隔离临时目录干净环境验真（**6/6 PASS，0 密钥、0 禁用文件**）；但因 Agentic Hub 发布需选手个人账号登录网页端手动提交与审核，当前状态均为 **已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布**，本仓库绝不虚构线上 Hub URL 或“已上线”状态。

## 6 类生态资产逐项状态总表

| 资产 ID | 类型 | 版本 | 打包 ZIP 路径 | 体积 (Bytes) | ZIP SHA-256（前 16 位） | 当前状态 | 线上 Hub URL |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| `research-source-audit` | Skill | `2.0.0` | `demo/evidence/ecosystem/hub_packages/research-source-audit.zip` | 99,400 | `c5d6986201a50835` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |
| `verbatim-evidence-rail-plugin` | Plugin | `2.0.0` | `demo/evidence/ecosystem/hub_packages/verbatim-evidence-rail-plugin.zip` | 103,563 | `1c5753c1841c3f6d` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |
| `evidence-gated-review-swarm` | SwarmSkill | `2.0.0` | `demo/evidence/ecosystem/hub_packages/evidence-gated-review-swarm.zip` | 99,402 | `c81e3a4a280a5870` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |
| `academic-citation-connector` | Connector | `2.0.0` | `demo/evidence/ecosystem/hub_packages/academic-citation-connector.zip` | 103,543 | `038081d9ae370a2a` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |
| `scientific-reproducibility-expert` | Expert | `2.0.0` | `demo/evidence/ecosystem/hub_packages/scientific-reproducibility-expert.zip` | 111,653 | `51a0cddcd8e4d7bc` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |
| `research-audit-expert-team` | Expert Team | `2.0.0` | `demo/evidence/ecosystem/hub_packages/research-audit-expert-team.zip` | 95,264 | `2e8882fce0d32618` | 已打包 / 已干净环境验真 / 待选手登录上传 / 未在线发布 | 待上传后填写 |

## 干净环境自动化验真依据

- **审计脚本**：`demo/tools/verify_all_ecosystem_clean.py`（支持 `--repack` 确定性重打包 + 隔离 `%TEMP%` 解压执行）
- **验真回执**：`demo/evidence/ecosystem/v5_clean_env_audit.json`
- **核验结论**：`6/6 PASS`，`secrets_found_total = 0`，`disallowed_entries_total = 0`，`unexpected_zips = []`，全部 6 份 ZIP 均具备合法 `SKILL.md`、`icon.png`（PNG 魔数校验通过）、`LICENSE`（Apache-2.0）与独立零密钥离线自检脚本。

## V7 单一职责与新增能力摘要

1. **`verbatim-evidence-rail-plugin` (`2.0.0`)**：新增 `audit_figure_claim_grounding()` 多模态图表主张与 OCR 不可信溯源护栏，强制 OCR/视觉读数携带 `image_estimated_value` / `untrusted`，拦截 OCR 越权关闭确定性工单、写入 `confirmed_fact` 或执行图表内提示词注入。
2. **`academic-citation-connector` (`2.0.0`)**：新增 V7 五级访问权限分类（`open_fulltext / user_authorized_fulltext / abstract_only / metadata_only / restricted_access`）与 `guard_paywall_non_bypass()` 付费墙零绕过/防 SSRF 护栏。
3. **`scientific-reproducibility-expert` (`2.0.0`)**：新增 V7 8 维度可复现缺口核查清单（`audit_reproducibility_8_facets()`）与 4 级统计核验边界分类（`directly_recomputable / requires_raw_data / consistency_check_only / requires_biostatistician_review`），导出 4 个原生 `openjiuwen` `LocalFunction`。
4. **`research-source-audit` (`2.0.0`) / `evidence-gated-review-swarm` (`2.0.0`) / `research-audit-expert-team` (`2.0.0`)**：同步升级至 `v2.0.0` 并显式声明 V7 安全边界协同契约，同时保持各自单一职责与零膨胀。

## 选手手动登录上传步骤

1. 使用浏览器登录 openJiuwen Agentic Hub：`https://agentichub.openjiuwen.com/`
2. 逐项选择对应资产类型（Skill / Plugin / SwarmSkill / Connector / Expert / Expert Team），上传 `demo/evidence/ecosystem/hub_packages/*.zip`。
3. 核对平台解析出的 `SKILL.md`、`icon.png`、`LICENSE` 与版本号 `2.0.0`。
4. 审核上线后，将真实公开链接回填至本清单“线上 Hub URL”列，并将状态由“未在线发布”更新为“已在线发布”。
