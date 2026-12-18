# 《论衡 LunHeng》V8.0.0-rc.1 — 独立发布前审计报告

- **审计对象**：分支 `release/v8.0.0-rc1`（切自 Round 4.1 正式认证提交 `c221eb04fd44966322ba5f97e1b870e3bf8cda8a`）
- **源码冻结审计**：`git diff c221eb04 -- demo/` 结果为空（**0 行业务源码改动**），确保 Round 4.1 全量测试与实机验收结论在 RC1 保持完整有效性
- **审计机读回执**：[`v8-rc1-verification-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/RC1/v8-rc1-verification-receipt.json)

---

## 1. Windows 双形态发行物复核（历史认证复用 + 实时哈希校验）

由于 RC1 零源码修改且遵循低资源规范不重复压缩 200 MB 发行包，本轮对全部 Windows 交付物执行了流式 SHA-256 逐一复验并核查 Round 4.1 实机回执完整性：

| 审查项 | 复核方式 | 实时结论 |
|---|---|---|
| `论衡-V8-Round4-Windows-x64-免安装.zip` (`209,553,466 B`) | 实时流式 SHA-256 复验 | **PASS**（`cf02144d...d37e3`，与 `v8-round4-release-manifest.json` 和 `SHA256SUMS.txt` 逐字节一致） |
| `论衡-V8-Round4-安装程序.exe` (`188,767,987 B`) | 实时流式 SHA-256 复验 | **PASS**（`4ec7aabc...95972`，逐字节一致） |
| 原生 `论衡.exe` (`76,288 B`) | 发行清单校验 | **PASS**（`37827c5e...ba498da`，MinGW-w64 无时间戳编译） |
| 实机验收回执复用（Suite A / B / B.2 / C） | 核验历史回执 `v8-round4-windows-release-receipt.json`（标记为 Round 4.1 历史认证，未在非 Windows 环境冒充） | **PASS**（中文空格路径便携版 + NSIS 安装/重启/卸载零残留 + 9 DB 逐字节保留 + 重装读旧数据 + `26,884` 条目 0 泄露） |
| 部署指南与安全隐私说明 | 核查 `V8_ROUND4_DEPLOYMENT_GUIDE.md` 与 `V8_ROUND4_SECURITY_REPORT.md` | **PASS**（清晰标注本地环回监听、无代码签名 SmartScreen 说明、DPAPI 凭据隔离） |

---

## 2. 科研可信度 10 项核心不变量复核

| 编号 | 科研可信度原则 | RC1 核查证据 | 结果 |
|---:|---|---|---|
| 1 | 确定性规则与模型候选建议严格分离 | `model_resilience_v4.py` 强制标注 `execution_source`（`local_offline_rules` vs `live_online_call`），离线模式下 `llm_called=false` | **PASS** |
| 2 | 模型不可自行确认或关闭作者工单 | RC1 实时请求 `POST /api/v8/tickets (actor=model, to_status=Resolved)` 返回 **HTTP 403** | **PASS** |
| 3 | 作者拥有最终确认权 | RC1 实时请求 `POST /api/v8/tasks (action=resume, actor=model, human_approved=True)` 返回 **HTTP 403**；`actor=author` 签核后状态转 `completed` | **PASS** |
| 4 | 逐字引用必须真实命中原文 | `VerbatimEvidenceRail` 拦截未绑定原文的 `span_unbound` 幻觉引文；EA-12 回归验证 NFKC 连字匹配与伪造引文拦截 | **PASS** |
| 5 | 证据不足必须标记不确定 | 规则引擎与跨论文引擎对缺失信息输出 `未报告` / `证据不足` / `无法验证`，不捏造确定结论 | **PASS** |
| 6 | 同源多角色不可冒充独立专家 | `expert_collaboration_v2.py` 7 信号反伪独立性审查（`V8-V4-09` 实测 `independent_consensus_allowed: false`、`majority_vote_used: false`） | **PASS** |
| 7 | 隐藏 CoT 不可伪造或展示为真实推理 | 轨迹浏览器严格披露 `hidden_chain_of_thought_fabricated: false`，仅展示可验证工具/规则/状态跃迁日志 | **PASS** |
| 8 | 规则演进必须经过人工审批 | 候选规则晋升仅允许人类作者确认，模型自动入生产被硬阻断 | **PASS** |
| 9 | A/B 回归门禁不可绕过 | 长期任务中心经验晋升在未通过 A/B 回归前返回 **HTTP 400**（Stage 2 回执核验） | **PASS** |
| 10 | 审计记录不可静默篡改 | SQLite 触发器禁止 `UPDATE/DELETE` 审计表 + SHA-256 链式哈希逐条校验（`audit_chain.valid: true`） | **PASS** |

---

## 3. Benchmark V4（48 例）独立抽查复核

- **4 份冻结 Round 3 原始文件实时 SHA-256 复核**：`v8_round3_workflow_cases.json`、`v8_round3_adversarial_cases.json`、`v8_round3_benchmark_receipt.json`、`v8_round3_error_analysis.json` **4/4 完整未篡改**（历史 12 项失败记录原样保留）。
- **48 例组成与反作弊抽查**：`14` V3 工作流（FPR `0.1429 → 0.0`）+ `12` V3 对抗 + `12` EA 回归 + `10` V4 新难题 = **48/48 PASS**；6 核心引擎静态扫描 `0` case-ID 硬编码，动态随机 UUID 稳定，正文内容变异精准触发 `False → True` 翻转，零分母分层全部诚实返回 `null`（`0` 违规）。
- **认识论提醒**：有限 48 例离线基准仅证明规则精确度、防退化与证据定位可靠性，**绝不宣称开放世界 100% 准确率**。

---

## 4. 评委易误解风险点自查

- 检查前端 `index.html`、`v8_workspace_v3.js`、`v8_workspace_v3.css`：
  - 确认未宣称“AI 自动预测论文录用概率”（明确标注不预测录用）；
  - 确认未将离线规则结果伪装成在线多模型评测得分（在线状态诚实展示 `Pending External API Credentials`）；
  - 确认光栅图反推数值区分 5 级溯源层级，不冒充原始实验数据。
