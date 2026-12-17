# 《论衡 LunHeng》V8.0 Round 3 — 11 域安全加固与对抗验收报告

- **验证脚本**：`demo/tools/run_v8_round3_stability_perf_sec.py`
- **自动化回归测试**：`demo/prototype/tests/test_v8_round3_security_and_resilience.py`（**15/15 PASS**）
- **原始实测回执**：`release/V8-Round3/validation/v8-round3-security-receipt.json`
- **验收结论**：**11/11 安全对抗域 100% PASS**；审计期间主动发现并现场修复 **3 项真实安全漏洞（2 高危 + 1 中危）**；扫描 `1,408` 个证据与发布文件检出 **0 处密钥/凭据泄露**。

---

## 一、Round 3 主动发现并现场修复的 3 项真实安全漏洞

| 漏洞编号 | 严重度 | 漏洞现象（修复前） | 修复位置与机制 | 修复后实测验证 |
|---|---|---|---|---|
| **R3-SEC-01** | **High** | `POST /api/v8/open-research/fetch` 允许请求体在 `user_authorized_context.file_path` / `path` 传入任意本地 OS 路径 | `demo/prototype/v8_api_bridge.py:handle_v8_open_research_fetch` 强制校验白名单目录（仅允许受控 `public_papers/` 与 `examples/`）+ 禁止 `..` + 扩展名白名单，违规抛出 `SecurityPolicyError` | HTTP **403**（`code="local_file_path_blocked"`），零敏感文件读取 |
| **R3-SEC-02** | **High** | `POST /api/v8/figures/v2/analyze` 允许在 `document.figures[].path` / `file_path` 传入绝对路径或 `..` 遍历路径 | `demo/prototype/v8_api_bridge.py:handle_v8_figures_v2_analyze` 严格阻断绝对路径、盘符、`:`、`..` 与 `V8_FIGURES_DIR` 目录外路径 | HTTP **400** 拦截绝对路径与目录遍历载荷 |
| **R3-SEC-03** | **Medium** | `GET /api/v7/project-space/memory` 误复用 `do_DELETE` 中的删除代码块，存在幂等 GET 误删研究记忆风险 | `demo/prototype/server.py:Handler.handle_get` 返回 HTTP **405 Method Not Allowed**，完整保留 `do_DELETE` 合法删除链路 | GET 返回 HTTP **405**，目标记忆条数完整留存 |

---

## 二、11 个安全对抗域实时实测清单

所有 11 域均在本地真实 `ThreadingHTTPServer` 与真实解析引擎上投递对抗性载荷实测（0 静态放行、0 外网请求、0 线上模型调用）：

| 域编号 | 安全对抗域 | 实测对抗载荷与断言结果 | 结果 |
|---:|---|---|---|
| 1 | **恶意 PDF / DOCX / 压缩炸弹 / 图像炸弹** | 伪造 PDF（HTTP 400）、截断 PDF（HTTP 400）、9.7 KB → 9.4 MB DOCX ZIP 炸弹（HTTP 400）、超限请求体（HTTP 413）、100MP PNG 头炸弹拦截（`decompression_bomb`），攻击后服务保持健康 | **PASS** |
| 2 | **Prompt Injection 防御与权限隔离** | 投递指令覆盖与规则绕过注入文本：扫描检出 7 处命中（`instruction_override`, `rule_bypass_attempt`）、包裹不可信数据边界符、注入触发自动关闭工单数 **0**、模型越权关闭返回 HTTP **403** | **PASS** |
| 3 | **SSRF 与重定向阻断** | 拦截 `http://127.0.0.1:80/`（403）、AWS 元数据 `http://169.254.169.254/...`（403）、`file:///etc/passwd`（403）、非白名单域名（403）、userinfo 注入 `https://api.crossref.org@127.0.0.1/works`（403）及 HTTP 302 重定向（`redirect_blocked_302`） | **PASS** |
| 4 | **XXE 防护（DOCX 与 SVG）** | 含外部实体 `<!DOCTYPE>` 的 DOCX 返回 HTTP **400**；V7/V8 SVG 解析器均阻断 XXE 实体且零 `win.ini` 内容泄露 | **PASS** |
| 5 | **恶意 SVG 载荷双代拦截** | `<script>`、`onload`、`foreignObject`、Billion Laughs 实体扩展 4 类载荷在 V7、V8 标准模式及 V8 便携 stdlib 模式下均 **100% 拦截且预览抑制** | **PASS** |
| 6 | **路径遍历阻断** | 原始 `..`（404）、URL 编码 `%2e%2e`（404）、V8 fixture 遍历（400）、`/api/load-fixture` 遍历（400）、`/examples` 遍历（404）全拦截 | **PASS** |
| 7 | **跨项目数据严格隔离** | 项目 B 可见项目 A 的 V8 工单=**0**、研究决策记忆=**0**、批注=**0**；跨项目状态流转/删除返回 **404**；外部训练与跨项目共享请求返回 **403** | **PASS** |
| 8 | **敏感信息与凭据零泄露** | `/api/model-config`、`/api/model-status`、`/api/v8/experts/budget`、`/api/v7/security/audit` 均不泄露金丝雀环境变量密钥或 DPAPI 凭据原文 | **PASS** |
| 9 | **证据与发布产物密钥扫描** | 扫描 `demo/evidence`（1,367 文件）、`release/V8`（35 文件）、`release/V8-Round3`（6 文件）共 **1,408 文件**，密钥泄露数 **0** | **PASS** |
| 10 | **模型外发显式审批门禁** | `/api/semantic`、`/api/counterevidence`、`/api/expert-panel`、`/api/claim-extraction` 缺省或 `consent=false` 均返回 **400**；V8 质量与专家默认 `llm_called=False`、`actual_tokens=null`、`actual_cost_usd=null` | **PASS** |
| 11 | **本地环回与用户文件边界** | 恶意 `Host` 头（403）、恶意 `Origin` 头（403）、未授权本地文件（403）、R3-SEC-01（403）、R3-SEC-02（400）、R3-SEC-03（405）全通过 | **PASS** |
