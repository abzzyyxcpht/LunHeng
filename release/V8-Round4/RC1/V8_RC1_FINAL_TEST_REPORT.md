# 《论衡 LunHeng》V8.0.0-rc.1 — 最终回归与候选版本验证测试报告

- **候选版本**：`8.0.0-rc.1`（分支 `release/v8.0.0-rc1`，切自 Round 4.1 提交 `c221eb04fd44966322ba5f97e1b870e3bf8cda8a`）
- **源码变更审计**：`git diff c221eb04 -- demo/` 为空（**`0` 个源码文件变更**），遵循低资源规范完整复用 Round 4.1 原始回执并执行 RC1 独立冒烟复测
- **RC1 本轮新增实测回执**：[`v8-rc1-verification-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/RC1/v8-rc1-verification-receipt.json)（**`all_passed: true`**，单进程低优先级耗时 `53.54 s`）

---

## 1. RC1 本轮新增轻量独立验证明细（零源码修改、零缓存残留）

| 验证维度 | 本轮实测项 | 实测结果 |
|---|---|---|
| **评委 10 步离线体验全闭环** | `/api/health` → 建项目 → 导入真实 QASPER 12 页 PDF → 质量 V2 Markdown 报告 → 创建工单 V2 → 模型越权关单（**HTTP 403**）→ 修订定向复核 → 长期任务中断 `recoverable` → WAL 零重复续跑（`duplicate_executions=0`）→ 模型越权审批（**HTTP 403**）→ 作者确认 `completed` + SHA-256 审计链有效 → 在线模型诚实状态 | **13/13 PASS** |
| **CLI / MCP / WorkSwarm** | WorkSwarm 独立运行时自动探测（`available: true`, `workswarm 0.2.7`, `openjiuwen 0.1.19`）；CLI `v8-model-eval --mode readiness` 退出码 `0` 且 `Pending External API Credentials`（`0` 调用 / `$0.00`）；MCP 6 确定性工具完整注册 | **PASS** |
| **Benchmark V4 独立复核** | 48 例清单完整；4 份 Round 3 冻结基准文件实时 SHA-256 100% 一致；0 case-ID 硬编码；动态 UUID 与内容变异翻转记录复核；0 处零分母违规 | **PASS** |
| **前端 6 工作空间与认识论审计** | 原生印章 Logo 保留；6 标签持久化零闪烁 `.v8w-shell`；0 处泛黄复古/羊皮纸配色；离线/未配置诚实文案齐全；无伪造录用概率 | **6/6 PASS** |
| **上游通用候选补丁** | `release/V8-Round4/upstream_contributions/test_upstream_candidate.py`（`-B -p no:cacheprovider`） | **4/4 PASS** (`7.92 s`) |
| **源码冻结不变量** | `git diff c221eb04 -- demo/` | **0 差异（严格冻结）** |
| **全部历史基线 SHA-256 复验** | V7 `360/360` + 比赛 ZIP `51b74607...` + V8-R3 `35/35` + Round 4.1 `63/63` + Final-Cert `15/15` + 7 套 Hub ZIP CRC/安全 | **100% PASS** |

---

## 2. 复用的 Round 4.1 全量原始回执（因 RC1 源码零变更保持 100% 有效）

| 历史认证项 | 原始回执路径 | 原始通过成绩 | 复用依据 |
|---|---|---|---|
| **全仓库 112 套件跨版本回归** | `Final-Certification/v8-round4-1-full-regression-receipt.json` | **112/112 套件、1,252/1,252 用例 PASS**（0 FAIL / 0 SKIP / 0 ERROR） | `demo/` 源码 0 变更 |
| **Windows 11 实机 Suite A/B/B.2/C** | `validation/v8-round4-windows-release-receipt.json` | 免安装中文空格路径 + NSIS 安装/重启/卸载零残留 + 9 DB 逐字节保留 + 重装读旧数据 + `26,884` 条目安全扫描全过 | 双发行包 SHA-256 实时复验一致 |
| **长期任务中心 OS 强杀恢复** | `Final-Certification/v8-round4-1-long-task-cert-receipt.json` | 9/9 FSM 全态、12 并发 12×200、强杀 PID `50912→77140` WAL `integrity_check=ok`、`duplicate_executions=0` | `long_task_center_v4.py` 0 变更 |
| **Benchmark V4 反作弊审计** | `Final-Certification/v8-round4-1-benchmark-audit-receipt.json` | **48/48 PASS**，0 硬编码，4 冻结 V3 intact | 引擎与用例 0 变更 |
| **Playwright 6 标签 × 5 视口 E2E** | `validation/v8-round4-e2e-receipt.json` | **19/19 PASS**，`1440/1280/1024/768/390px` 溢出 `0px` | 前端源码 0 变更 |
| **安全 13 域 / 性能 10 项 / 35s 压测** | `validation/v8-round4-{security,performance,stability}-receipt.json` | 安全 **13/13**、性能 **10/10 低于 P95**、压测 **1,634 请求 0 错误** | 后端与依赖 0 变更 |
| **异构模型适配契约与 10 故障降级** | `validation/v8-round4-model-eval-receipt.json` | **21/21 pytest**、**9/9 契约**、**10/10 故障降级 PASS** | `model_resilience_v4.py` 0 变更 |
| **7 套 Agentic Hub 隔离沙箱** | `validation/v8-round4-ecosystem-receipt.json` | **7/7 ZIP `exit=0` PASS**，0 泄露 | 7 ZIP SHA-256 实时复验一致 |
