# 10｜《论衡 LunHeng》全栈工程与发行测试报告

本报告汇总 **V8.0.0-rc.1** 复用的 Round 4.1 全量认证回执（因 RC1 对 `demo/` 业务源码执行 `0` 行修改，历史回执 100% 有效）以及 RC1 本轮新增的轻量独立烟测结果。

---

## 1. 全仓库跨版本回归测试（112 套件 / 1,252 用例全绿）

回执：`release/V8-Round4/Final-Certification/v8-round4-1-full-regression-receipt.json`

| 归属组别 | 套件数 | 通过套件 | PASS | FAIL | SKIP | ERROR |
|---|---:|---:|---:|---:|---:|---:|
| V8 Round 4 + 上游候选补丁 | 5 | 5 | 64 | 0 | 0 | 0 |
| V8 Round 3 | 3 | 3 | 73 | 0 | 0 | 0 |
| V8 Round 2 | 4 | 4 | 47 | 0 | 0 | 0 |
| V8 Round 1 | 4 | 4 | 51 | 0 | 0 | 0 |
| V7 Flagship | 6 | 6 | 72 | 0 | 0 | 0 |
| V6 Flagship | 5 | 5 | 38 | 0 | 0 | 0 |
| V5 Flagship（含 CLI/FastMCP/Native MCP 对等） | 2 | 2 | 14 | 0 | 0 | 0 |
| Core / CLI / MCP / 8 套隔离桌面套件 | 83 | 83 | 893 | 0 | 0 | 0 |
| **总计** | **112** | **112** | **1,252** | **0** | **0** | **0** |

---

## 2. 专项深度验证汇总

- **RC1 本轮轻量独立烟测**（`RC1/v8-rc1-verification-receipt.json`）：评委 10 步全流程 **13/13 PASS**、WorkSwarm `0.2.7` 自动发现、6 工具 MCP、CLI 诚实离线就绪、`ToolBudgetAuditRail` **4/4 PASS**、6 项 UI/认识论检查全过、源码差异 `0`。
- **Windows 11 真机洁净验收**（`validation/v8-round4-windows-release-receipt.json`）：中文空格路径便携版 + 原生 `论衡.exe` GUI + NSIS 安装/重启/卸载零残留（`remaining_program_files: []`）+ 9 DB 逐字节保留 + 重装读旧数据 + `26,884` 条目 0 泄露全过。
- **长期任务中心 OS 强杀实测**（`Final-Certification/v8-round4-1-long-task-cert-receipt.json`）：9/9 状态、12 并发 12×200、硬杀 PID `50912→77140` WAL `integrity_check=ok`、`duplicate_executions=0`。
- **Playwright 6 标签 × 5 视口 E2E**（`validation/v8-round4-e2e-receipt.json`）：**19/19 PASS**，全视口 `0px` 水平溢出，0 console/page/5xx 错误。
- **安全 / 性能 / 稳定性**（`validation/v8-round4-{security,performance,stability}-receipt.json`）：安全 **13/13**、性能 **10/10 低于 P95 阈值**（首页 `52.25 ms`、12 页 PDF 导入 `1,062.04 ms`、证据定位 `0.04 ms`、报告生成 `122.96 ms`）、35.21s 并发压测 **1,634 请求 0 错误**（RSS `+19.44 MB`）。
- **异构模型契约与容灾降级**（`validation/v8-round4-model-eval-receipt.json`）：**21/21 pytest** + **9/9 供应商契约** + **10/10 故障降级 PASS**。
- **7 套 Agentic Hub 资产洁净沙箱**（`validation/v8-round4-ecosystem-receipt.json`）：**7/7 PASS**，0 泄露。
