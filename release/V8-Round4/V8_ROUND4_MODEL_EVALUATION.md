# 《论衡 LunHeng》V8.0 Round 4 — 异构模型适配、诚实评测与 10 类故障降级报告

- **版本基线**：`V8.0 Round 4`（分支 `feature/v8-round4-release-readiness`）
- **生成与验证脚本**：`demo/tools/run_v8_round4_model_eval.py`（核心引擎 `demo/prototype/model_resilience_v4.py`）
- **原始机读回执**：`release/V8-Round4/validation/v8-round4-model-eval-receipt.json`
  - 回执 SHA-256：`683e42849f20e15b41043ba6b7e5eda3d4e5834d51b3b9c096adec0a7025703f`
- **自动化测试**：`demo/prototype/tests/test_v8_round4_model_resilience.py`（**21/21 PASS**）
- **密钥泄露扫描**：`clean = true`（扫描 892 节点 / 28,003 字符，**0 命中**）

---

## 1. 在线多模型对照评测诚实结论

| 指标 / 状态项 | 实测结果 | 说明 |
|---|---|---|
| 在线多模型对照状态 | **`Pending External API Credentials`** | 严格诚实标记，绝不以离线规则或受控桩伪装在线大模型 |
| 需满足的最低门槛 | `>= 2` 个独立、有余额的不同模型供应商 | 当前本机仅检测到 1 个已配置供应商（`MiniMax`，历史实测返回 HTTP 402 余额不足）；`DeepSeek` / `DashScope` / `Anthropic` / `ModelArts` 尚未配置有效凭据 |
| 实际发起线上模型调用次数 | **`0`** | 0 次外网调用，0 次读取/打印原始 DPAPI 密钥 |
| 实际消耗 Token / 费用 | **`null` / `$0.00`** | 未发生真实在线调用时一律为 `null` / `0.0`，绝不编造 |
| 11 项在线多模型对比指标 | 全部 **`null`** | 任务完成率、证据引用正确率、逐字引文命中率、不确定性表达质量、错误建议率、反证识别能力、平均延迟、P95 延迟、实际 Token、实际成本、超时与失败率 |

> **严格五源分离原则 (`execution_source_separation`)**：
> 1. `live_online_call`：真实付费/授权线上模型 API 调用（本轮为 0）。
> 2. `local_offline_rules`：本机离线确定性规则与适配契约检查（Part B1 / B2）。
> 3. `cache_hit`：只读缓存命中（绝不计为在线推理）。
> 4. `controlled_fault_injection_test`：本机回环 `LocalModelFaultStubServer` 受控故障注入测试（Part B3）。
> 5. `historical_eval`：历史 V6/V7 离线对照参考，明确与本轮隔离，不冒充本轮在线多模型成绩。

---

## 2. Part B1：异构多厂商模型适配契约审计（9/9 PASS）

覆盖 **6 类模型供应商标签**（`Anthropic`、`DashScope`、`DeepSeek`、`MiniMax`、`ModelArts`、`OpenAI-Compatible`）、**5 个内置预设**、**7 套异构角色档案**（OpenAI + Anthropic 双协议）：

1. **配置与协议归一化**：拒绝未知协议、拒绝非本机明文 HTTP、拒绝配置 JSON 内嵌 `api_key` 明文、拒绝带查询串的 URL、校验 `timeout` 与 `max_tokens` 区间、强制 Anthropic 最小预算。
2. **统一错误分类器 (`classify_model_error_v4`)**：将外部账户余额不足（HTTP 402）严格分类为 `external_billing_blocked_402` 且 `is_model_capability_failure = false`（绝不误报为模型能力缺陷）。
3. **有界重试与速率退避**：尊重 `Retry-After` 响应头，严格限制最大重试次数与退避时长，对 HTTP 402 立即短路不浪费重试。
4. **隐私授权硬门禁 (`PrivacyConsentError`)**：未经显式 `consent=True` 严禁发送任何稿件文本。
5. **不可篡改模型审计链 (`ModelAuditLoggerV4`)**：SQLite WAL + SHA-256 哈希链 + `BEFORE UPDATE / BEFORE DELETE` 防篡改触发器。
6. **DPAPI 凭据隔离**：评测脚本仅调用脱敏接口 `detailed_model_status()`，绝不读取、打印或写入原始 API 密钥。

---

## 3. Part B3：10 类真实故障与降级场景验证（10/10 PASS）

全部 10 个场景均针对真实本机回环 TCP 服务器（`LocalModelFaultStubServer`）和真实确定性引擎 + Ticket V2 + SQLite WAL 审计链运行，总耗时 `12,293.87 ms`，模型审计链（12 条，头哈希 `27c64083...`）与工单审计链（5 条，头哈希 `43956988...`）均 `valid = true`：

| # | 场景 ID | 注入故障 / 输入 | 分类结果 | 最终状态 | 核心不变量验证 |
|---:|---|---|---|---|---|
| 1 | `model_normal_grounded` | 正常返回含 2 条逐字引文的结构化 JSON | `null` (HTTP 200) | `completed_candidate_only` | 仅作候选建议，工单保持 `Awaiting Author`，`actual_tokens=null` |
| 2 | `model_timeout` | 超过客户端读取超时 | `timeout` | `completed_degraded` | 确定性核查不受影响，SQLite WAL 续跑复用 3 步（`wal_run_id=expv8_a54eaadbc845473c`） |
| 3 | `http_402_billing` | 上游返回 HTTP 402 余额不足 | `external_billing_blocked_402` | `completed_degraded` | `is_model_capability_failure=false`，0 次无效重试，安全降级离线规则 |
| 4 | `http_429_rate_limit` | 上游返回 HTTP 429 + `Retry-After: 2` | `rate_limited_429` | `completed_degraded` | 有界重试 2 次（退避上限 `[1.0s, 1.0s]`），耗尽后平滑降级离线规则 |
| 5 | `http_500_server_error` | 上游返回 HTTP 500 内部错误 | `upstream_server_error_5xx` | `completed_degraded` | 确定性发现完整保留，双审计链有效 |
| 6 | `network_disconnected` | 本机未监听端口真实 `ConnectionRefused` | `network_unreachable` | `completed_degraded` | 零崩溃，完整交付离线核心核查 |
| 7 | `malformed_response_json` | 损坏 JSON + 非法 Schema | `malformed_payload` | `completed_degraded` | 安全拒收（`parsed=None`），工单与审计状态零污染 |
| 8 | `empty_model_response` | 空字符串内容 + 空 `choices` 数组 | `empty_response` | `completed_degraded` | 输出诚实不确定性提示，保留全部确定性发现 |
| 9 | `evidence_lacking_output` | 捏造不存在原文引文与伪造段落号 | `span_unbound` | `quarantined_span_unbound` | `VerbatimEvidenceRail` + `verify_verbatim_quote_v2` 隔离 2/2 虚构引文，`promoted=0` |
| 10 | `model_conflicts_with_deterministic_rules` | 模型声称无冲突并尝试直接关闭工单 | `epistemic_permission_denied_403` | `deterministic_finding_preserved_model_blocked` | 3 项确定性冲突保留，`EpistemicPermissionError (HTTP 403)` 拦截 `model`/`agent` 关单，WAL 幂等重放 `duplicate_executions=0` |

---

## 4. 如何复现（含获得有效密钥后运行真实在线对照）

```powershell
# 离线执行完整契约 + 就绪探针 + 10 类故障降级套件（0 费用，0 外网）
cd demo
python tools/run_v8_round4_model_eval.py

# 或通过 CLI
python -m prototype.cli v8-model-eval --mode full
python -m prototype.cli v8-model-eval --mode readiness
```

待用户自行配置至少 **2 个有效且有余额的不同供应商 API 密钥**（如 DeepSeek + DashScope / MiniMax / ModelArts）并在 UI「联网与模型」显式开启发送授权后，即可按同一 `ResilientModelGatewayV4` 契约输出真实在线多模型对比回执，自动填充全部 11 项对照指标并独立记录真实 Token 与费用。
