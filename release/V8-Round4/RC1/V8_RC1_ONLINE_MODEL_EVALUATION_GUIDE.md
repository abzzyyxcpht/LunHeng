# 《论衡 LunHeng》V8.0.0-rc.1 — 在线异构多模型对照评测执行指南

- **当前认证状态**：**`Pending External API Credentials`**
- **实测在线付费调用数**：`0` 次
- **实测产生费用**：`$0.00` USD
- **全部 11 项在线多模型对比指标**：严格保持 `null`（绝不以离线规则基准或历史单模型结果冒充）
- **离线已认证能力**：6 供应商（Anthropic / DashScope / DeepSeek / MiniMax / ModelArts / OpenAI-Compatible）**9/9 适配契约 PASS** + **10/10 受控故障降级 PASS** + **21/21 pytest PASS**（回执：[`../validation/v8-round4-model-eval-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/validation/v8-round4-model-eval-receipt.json)）

---

## 1. 为什么当前保持 `Pending External API Credentials`

宿主机目前仅检测到 1 个已配置供应商（MiniMax，且历史在线探针因账户余额不足返回 `HTTP 402`），低于异构多模型对照评测所需的 **≥ 2 个独立有余额供应商** 门槛。按照诚实边界原则：
- 不自动充值或购买 API 额度；
- 不把 `HTTP 402` 计费阻塞误标为模型能力失败（归类为 `external_billing_blocked_402`）；
- 不虚构 Token、延迟、成本或模型回答。

---

## 2. 拥有有效密钥后的一键复现步骤

### 2.1 配置至少 2 个独立有效余额环境变量（切勿写入 Git）

```powershell
# 示例：任选至少 2 个已充值供应商
$env:DEEPSEEK_API_KEY   = "<your-funded-deepseek-key>"
$env:DASHSCOPE_API_KEY  = "<your-funded-dashscope-key>"
# 其他可选：MODELARTS_API_KEY / ANTHROPIC_API_KEY / LUNHENG_API_KEY
```

### 2.2 执行离线就绪复核（零费用）

```powershell
cd demo
python -B -X utf8 -m prototype.cli v8-model-eval --mode readiness --json readiness.json --force
```

确认输出中 `distinct_configured_providers_count >= 2` 且目标供应商状态健康。

### 2.3 显式授权隐私脱敏后启动在线对照评测

```powershell
python -B -X utf8 -c "from prototype.v7_model_eval import run_v7_multi_model_eval; res = run_v7_multi_model_eval(online_profiles=['deepseek_chat', 'qwen_plus'], allow_external_transmission=True, redact_sensitive=True, repeats=3); print(res['eval_id'], res['online_summary'])"
```

---

## 3. 评测约束与 11 项统一对照指标

外发调用前强制触发隐私门禁（`allow_external_transmission=True` + `redact_sensitive=True` 对邮箱/ORCID/作者行/机构名自动脱敏），全部产出严格标记 `execution_source: "live_online_call"` 并自动计算 11 项指标：
1. `task_completion_rate`（任务完成率）
2. `evidence_citation_accuracy`（证据引用准确率）
3. `verbatim_quote_hit_rate`（逐字引文命中率）
4. `uncertainty_expression_quality`（不确定性表达质量）
5. `erroneous_suggestion_rate`（错误建议率）
6. `counter_evidence_detection`（反证发现率）
7. `mean_latency_ms`（平均延迟）
8. `p95_latency_ms`（P95 延迟）
9. `actual_tokens`（供应商实报 Token，失败/未调必为 `null`）
10. `actual_cost_usd`（按官方价目实算费用，未定价/失败必为 `null`）
11. `timeout_failure_rate`（超时与失败率，不含 402 外部计费阻塞）
