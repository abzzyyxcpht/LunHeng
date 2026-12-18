# 《论衡 LunHeng》V8 Round 4.1 — 阶段 0 现场接管与真实基线核查记录

- **核查时间（UTC）**：`2026-12-18T05:11Z`
- **活动 Worktree**：`e:\machinedeeplearning\HUAWEI云\openJiuwen智能体创新大赛\v8-round4-worktree`
- **活动分支**：`feature/v8-round4-release-readiness`（起点为 V8 Round 3 正式提交 `37ec5ae17449f63dd8b80a968c1ae57443c8baf3`）

---

## 1. 不可变历史基线实时核验结果

| 历史基线 | 真实核验值 | 完整性校验 | 状态 |
|---|---|---|---|
| **V7.0.0 Tag (`v7.0.0`)** | Annotated Tag `6efe95bf...` → Commit `76a39cdc6a256dafab8b361a3153d16f57945e76` | `release/V7/SHA256SUMS.txt` **`360/360 PASS (bad=0)`** | **INTACT** |
| **V7 正式比赛提交 ZIP** | `决赛交付/DEMO-不爱吃冻梨队-论衡.zip` | SHA-256 `51b74607c2283b47feebf76380c48886252874616cfabc6f3d97160fac37c577` | **INTACT** |
| **V8 Round 1** | Branch `feature/v8-next-generation` → `73fc8bddee7108b3b5946b945ebf244dfc985224` | Git 提交未变更 | **INTACT** |
| **V8 Round 2** | Branch `feature/v8-round2` (`v8-worktree/`) → `a1463bb4b36d3b6c181dc624bcb4b6418df26fed` | Git 提交未变更 | **INTACT** |
| **V8 Round 3** | Branch `feature/v8-round3-competition-excellence` (`v8-round3-worktree/`) → `37ec5ae17449f63dd8b80a968c1ae57443c8baf3` | `release/V8-Round3/SHA256SUMS.txt` **`35/35 PASS (bad=0)`** | **INTACT** |

---

## 2. 接管时已有回执与子代理产物盘点

所有 Round 4 子代理均已完成并退出（0 个悬挂运行子代理），产出全部落在 `v8-round4-worktree` 工作区，尚未创建最终 Git commit：

| 类别 | 原始机读回执路径 | 原始生成时间（UTC） | 核实状态 |
|---|---|---|---|
| Benchmark V4 & 12 EA 修复 | `release/V8-Round4/validation/v8-round4-benchmark-v4-receipt.json` & `v8-round4-ea-remediation-receipt.json` | `2026-12-18T04:44:24Z` | 48/48 PASS；EA 剩余弱点 0/12；V3 冻结摘要未改 |
| 异构模型适配与 10 场景降级 | `release/V8-Round4/validation/v8-round4-model-eval-receipt.json` | `2026-12-17T15:13:25Z` | 9/9 契约 + 10/10 故障场景 PASS；在线对比 `Pending External API Credentials` |
| openJiuwen 生态与 7 ZIP 沙箱 | `release/V8-Round4/validation/v8-round4-ecosystem-receipt.json` & `v8-round4-upstream-live-snapshot-20261217T151450Z.json` | `2026-12-18T04:35:31Z`（上游快照 `2026-12-17T15:14:50Z`） | `all_passed=true`；7/7 ZIP PASS（`Pending Manual Upload`）；`ToolBudgetAuditRail` 4/4 PASS |
| 13 域安全加固 | `release/V8-Round4/validation/v8-round4-security-receipt.json` | `2026-12-18T04:56:07Z` | 13/13 PASS（0 密钥泄露） |
| 10 项性能与 35s 稳定性压测 | `release/V8-Round4/validation/v8-round4-performance-receipt.json` & `v8-round4-stability-receipt.json` | `2026-12-18T04:52:46Z` | 10/10 低于 P95 阈值；1,634 请求 0 错误 |
| Playwright 6 标签页 × 5 视口 E2E | `release/V8-Round4/validation/v8-round4-e2e-receipt.json` | `2026-12-18T04:48:44Z` | 19/19 PASS；5 视口 0px 横向溢出 |

---

## 3. 阶段 1 真机首测发现的真实生产缺陷与加固修复

在 Round 4 首次真机洁净 Windows 免安装验收（`task-4086`）中，发现一个**真实跨模块启动缺陷**：
- **现象**：独立运行打包后的 `runtime\python.exe -m prototype.server` 或导入 `prototype.model_resilience_v4` 时，因内置 `runtime/python313._pth` 未挂载同级 `studio-sdk` 且 `prototype/privacy_logging.py` 未做容错捕获，抛出 `ModuleNotFoundError: No module named 'openjiuwen.core'`。
- **根因**：此前仅 `desktop_web.py` 在子进程中手动挂载 `studio-sdk`，导致 CLI / 独立服务端 / 洁净免安装环境下调用 Round 4 模型模块时失败。
- **Round 4.1 根因修复**：
  1. 在 `demo/prototype/privacy_logging.py` 中自动探测并挂载同级 `runtime/studio-sdk`，且在无 `openjiuwen` 的极简纯标准库环境下优雅降级返回 `False` 而不崩溃；
  2. 在 `demo/tools/build_v8_round4_windows_release.py` 中为 V8 独立构建的 `runtime/python313._pth` 写入 `studio-sdk`（严禁改动 V7 `LunHeng-Portable/`）。
- **后续动作**：立即重建修复后的 V8 Windows 发行包，并在中文+空格路径执行完整的免安装 + NSIS 安装/重启/卸载/重装续读 + 包安全扫描三套验收。
