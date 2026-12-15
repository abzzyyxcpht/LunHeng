# 《论衡 LunHeng》Flagship V7 安全、隐私与供应链最终审计报告

- **审计版本**：`Flagship V7 Final Release (v7.0.0)`
- **审计证据来源**：
  - `demo/evidence/security/security_scan_v7.json`（联合 V6 6 项 + V7 12 项实测对抗审计，**18 / 18 PASS**）
  - `demo/evidence/security/sbom_v7.json` / `release/V7/SBOM.cdx.json`（主环境 CycloneDX 1.5 SBOM，179 组件）
  - `release/V7/binaries/release-manifest.json`（便携/安装版内置运行时精确依赖版本清单）
  - `demo/evidence/ecosystem/v5_clean_env_audit.json`（6/6 v2.0.0 Hub ZIP 独立洁净沙箱 0 密钥审计）
  - 公开仓 Git 全历史扫描（`git log --all -p`）：**`GIT_HISTORY_SECRET_HITS = 0`**

---

## 一、16 项安全与隐私防线逐项验收矩阵

| # | 安全/隐私审计维度 | 防御实现与代码位置 | 实测验证结果 | 状态 |
| :---: | --- | --- | --- | :---: |
| 1 | **SSRF 服务端请求伪造** | `academic-citation-connector` 与 `cross_paper_evidence.py` 强制 HTTPS 域名白名单，阻断 `127.0.0.1`、`localhost`、`169.254.169.254`、`[::1]`、`file://` | 6/6 SSRF 攻击向量拦截，0 外部网络发出 | **PASS** |
| 2 | **恶意 SVG / XXE / XSS 拦截** | `multimodal_figure_engine.py` 静态阻断 `<script>`、`on*` 事件、`javascript:`、`<!ENTITY>`、`<!DOCTYPE>`、`<foreignObject>` | `fig_malicious_security.svg` 100% 阻断并记录安全告警 | **PASS** |
| 3 | **PDF / 光栅图像解码与像素炸弹防护** | 限制最大文件体积、像素维度上限与压缩率，防止 OOM/解压缩拒绝服务 | V7 安全不变量对抗测试通过 | **PASS** |
| 4 | **路径穿越（Path Traversal）** | `ingest.py` / `dev_snapshot.py` 严格拒绝 `..`、绝对路径、符号链接与盘符逃逸 | V6/V7 安全单测与对抗探针全过 | **PASS** |
| 5 | **ZIP 炸弹与畸形归档防护** | 纯内存受限流式展开，校验总展开体积与成员数上限，拒绝损坏 CRC 归档 | V6 `archive_safety` + 17 套回归通过 | **PASS** |
| 6 | **外部论文 Prompt Injection 防御** | `security_audit.py` 双语 5 类注入检测 + 原文不可变 `<untrusted_manuscript_data>` 隔离包裹 | 10 项攻击 100% 检出；12 篇真实论文 1,498 段 **0 误报** | **PASS** |
| 7 | **跨项目数据隔离与防泄漏** | `projects_store.py` / `project_timeline.py` / `project_knowledge_space.py` 全表强校验 `project_id` | 跨项目读 0 泄漏、跨项目删返 `HTTP 404`（E2E & 30 分钟长稳验证） | **PASS** |
| 8 | **未授权外部模型外传门禁** | `v7_model_eval.py` / `server.py` 默认 `allow_external_transmission=False` | 默认 7/7 在线配置全部阻断为 `skipped_by_privacy_policy` | **PASS** |
| 9 | **凭据安全存储（禁止明文）** | `key_store.py` 使用 Windows DPAPI 加密存 `%LOCALAPPDATA%\LunHeng\api.key`，支持界面脱敏显示与清除 | 前端/API/报告/导出包 0 明文密钥 | **PASS** |
| 10 | **工作区、日志与发行包零泄密** | `dev_snapshot.check_contents` + `security_scan_v7.json` + `sync_public_repo.py` 扫描全部源码与 6 套 Hub ZIP | **0 密钥命中**（含 `sk-ant-`/`ghp_`/`gho_`/`oc_sk_`） | **PASS** |
| 11 | **Git 历史泄密扫描** | 对公开仓全历史执行 `git log --all -p` 正则扫描（覆盖 `HEAD b6a2257` 全提交） | **`GIT_HISTORY_SECRET_HITS = 0`** | **PASS** |
| 12 | **MCP 工具与本地回环权限边界** | HTTP 仅绑定 `127.0.0.1`；FastMCP 仅暴露 6 项只读确定性核查工具；`VerbatimEvidenceRail` 强白名单拦越狱工具 | 非白名单 `shell_exec` 100% 抛出阻断 | **PASS** |
| 13 | **作者独占确认权（防 AI 越权）** | `project_knowledge_space.py` 对 `confirmed_fact` 强制校验 `actor == 'author'`；规则工单禁止模型自动关闭 | `actor='agent'` 写入稳定返回 **`HTTP 403`**；HITL 真实阻断未批准步骤 | **PASS** |
| 14 | **审计链与内容哈希防篡改** | 论文文件、图表、跨论文原文片段、经验版本与发行清单均记录 SHA-256 哈希与不可变审计日志 | V6/V7 审计链与 `source_tree_sha256` 校验通过 | **PASS** |
| 15 | **超大文件与资源耗尽保护** | HTTP 接口按路由分级限制 `Content-Length`（`4 KB`–`9 MiB`），超时与异常均优雅恢复不崩进程 | 30 分钟长稳可控错误注入 0 未捕获异常 | **PASS** |
| 16 | **依赖供应链 SBOM 与 Hub 资产核验** | 生成主环境 CycloneDX 1.5 SBOM（179 组件）+ 便携版 `release-manifest.json` 内置包版本表；6 套 Hub v2.0.0 洁净沙箱验真 | 179 组件（2 项缺元数据诚实标 `UNKNOWN`）；6/6 Hub PASS（`Pending Manual Upload`） | **PASS** |

---

## 二、6 类 Agentic Hub 生态资产（v2.0.0）发布状态与安全边界

全部 6 套资产均已升级至 `v2.0.0`，补齐版本、输入输出协议、权限声明与安全边界，并通过独立临时沙箱 `verify_all_ecosystem_clean.py`（6/6 PASS，0 密钥泄露）：

| 资产 ID | 类型 | 版本 | 独立洁净沙箱 | 平台发布状态（诚实标注） |
| --- | --- | :---: | :---: | --- |
| `research-source-audit` | Skill | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
| `verbatim-evidence-rail-plugin` | Plugin | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
| `evidence-gated-review-swarm` | SwarmSkill | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
| `academic-citation-connector` | Connector | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
| `scientific-reproducibility-expert` | Expert | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
| `research-audit-expert-team` | Expert Team | `2.0.0` | **PASS (0 secrets)** | `Pending Manual Upload` |
