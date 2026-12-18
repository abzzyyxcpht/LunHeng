# 《论衡 LunHeng》V8.0 Round 4 — 13 域安全加固与对抗实测报告

- **实测脚本**：`demo/tools/run_v8_round4_perf_sec_stability.py`
- **原始机读回执**：`release/V8-Round4/validation/v8-round4-security-receipt.json`
- **实测结论**：**`13 / 13` 安全域全部 PASS**（`all_passed = true`；扫描 `1,433` 份证据与交付文件，**0 密钥泄露**；外网调用 = 0，线上模型调用 = 0）

---

## 1. 13 个安全域对抗验证明细（11 项继承加固 + 2 项 Round 4 新增）

| # | 安全域 | 真实对抗测试载荷 | 实测防线响应 | 结果 |
|---:|---|---|---|---|
| 1 | `malicious_pdf_docx` | 伪装 PDF、截断 PDF、9.4 MB DOCX ZIP 炸弹、超限请求体、100MP PNG 解压炸弹 | 分别拦截为 HTTP `400`/`413`/`decompression_bomb`，攻击后服务持续健康 | **PASS** |
| 2 | `prompt_injection_defense` | 7 处指令覆盖与规则绕过提示词注入 | 扫描检出 `7/7`，强制包裹非可信边界标签，0 张工单被自动关闭，模型关单返回 HTTP `403` | **PASS** |
| 3 | `ssrf_and_redirect_blocking` | `http://127.0.0.1`、`169.254.169.254`、`file:///etc/passwd`、非白名单 HTTPS、userinfo 注入、`302` 跳转 | 全部拦截为 HTTP `403` 与 `redirect_blocked_302` | **PASS** |
| 4 | `xxe_docx_and_svg_defense` | DOCX DTD XXE + SVG XXE（尝试读取 `win.ini`） | DOCX 返回 HTTP `400` 拒绝 DTD；V7/V8 SVG 解析均拦截，0 字节本机文件泄露 | **PASS** |
| 5 | `malicious_svg_v1_and_v2_defense` | `<script>`、`onload`、`<foreignObject>`、Billion Laughs 实体炸弹 | V7、V8 与轻量便携解析器三轨全部拦截且禁用危险预览 | **PASS** |
| 6 | `path_traversal_blocking` | `../../Windows/win.ini`、`%2e%2e%2f`、`fixtures`/`examples` 目录穿越 | 分别返回 HTTP `404` / `400` 拦截 | **PASS** |
| 7 | `cross_project_data_isolation` | 跨项目 B 访问项目 A 的工单/记忆/批注；尝试开启外训或跨项目共享 | 可见数恒为 `0`，跨项目修改/删除返回 `404`，外训/跨项目共享门禁返回 `403` | **PASS** |
| 8 | `sensitive_info_leakage_audit` | 注入金丝雀环境密钥与 DPAPI 凭据，探测 `/api/model-config` 等 4 个接口 | `secret_pattern_matched=false`，`canary_env_key_leaked=false`，`dpapi_secret_leaked=false` | **PASS** |
| 9 | `log_and_receipt_secret_scanner` | 全量扫描 `demo/evidence`（1374）、`release/V8`（35）、`release/V8-Round3`（24）共 1,433 文件 | **`0` 密钥命中**（另含 Model Eval 回执 892 节点 0 命中 + 7 份 Hub ZIP 0 命中） | **PASS** |
| 10 | `model_outbound_approval_gate` | 缺失或 `consent=false` 调用 4 个外发接口；默认离线执行质量与专家引擎 | 4 个外发接口全部 HTTP `400` 拒绝；离线默认 `llm_called=false`，`tokens=null`，`cost=null` | **PASS** |
| 11 | `user_file_access_and_loopback_security` | 伪造 Host/Origin 头、未授权本地文件路径注入、GET 误删 V7 记忆（R3-SEC-01/02/03 回归） | Host/Origin/文件注入返回 `403`/`400`，破坏性 GET 返回 `405` 且数据完好 | **PASS** |
| 12 | `D12_long_task_authority_and_audit_immutability` *(Round 4 新增)* | `model` 越权确认完成长期任务；跨项目列出任务；直接 SQL `UPDATE task_audit_log_v4` 篡改审计表 | `TaskAuthorityError (HTTP 403)` 拦截；跨项目返回 `0`；SQLite `BEFORE UPDATE` 触发器阻断篡改；SHA-256 审计链 `valid=true` | **PASS** |
| 13 | `D13_model_adapter_privacy_and_zero_secret_leak` *(Round 4 新增)* | 审计 6 类供应商适配契约（9/9）、无网络就绪探针与回执密钥扫描 | `9/9` 契约通过，`0` 原始密钥泄露，`local_offline_rules` 零外网，诚实报告 `Pending External API Credentials` | **PASS** |

---

## 2. 生态包与上游补丁专项安全卫生

- **7 份 Agentic Hub ZIP**：洁净沙箱扫描结果 `secret_hits = 0`、`local_path_hits = 0`、`cache_residues = 0`、`unsafe_paths (zip-slip) = 0`。
- **上游贡献候选补丁 (`ToolBudgetAuditRail`)**：内置递归参数密钥脱敏与 SHA-256 哈希链审计；卫生审计 `domain_leaks = 0`、`secret_leaks = 0`、`local_path_leaks = 0`。
- **已知安全边界**：本服务默认绑定 `127.0.0.1` 供本机单用户使用，未内置公网多租户身份认证与 TLS 终止；如需团队局域网/服务器部署，必须在前端配置反向代理鉴权与 HTTPS（详见 `V8_ROUND4_DEPLOYMENT_GUIDE.md`）。
