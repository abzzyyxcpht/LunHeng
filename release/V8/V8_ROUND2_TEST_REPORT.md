# 《论衡 LunHeng》V8.0 Next Generation — Round 2 测试与验证报告

- **测试时间**: 2026-12-17（本地 Windows 11 + Python 3.12 `.venv` + Chromium Playwright）
- **测试原则**: 所有结果均来自真实命令执行与真实浏览器交互，**零 Mock 核心业务、零修改测试预期迎合实现**。

---

## 1. 全量自动化测试总览（182 / 182 PASS）

| 测试套件 | 用例数 | PASS | FAIL / ERR | 耗时 | 覆盖范围 |
|---|---:|---:|---:|---:|---|
| `test_v8_scientific_quality_v2` | 9 | 9 | 0 | ~3.0 s | 5 大学科规则包、冲突检测、候选治理、11 项研究设计、12 项 A/B/C 统计、6 级主张、10 维质量、增量复核、20 例基准与反硬编码变异 |
| `test_v8_expert_collaboration_v2` | 14 | 14 | 0 | ~8.2 s | 7 类专家契约、Kahn DAG 路由、并行/串行/升级、5 阶段独立反证、反伪独立性、13 字段逐字校验、非多数投票裁决、WAL 暂停/恢复、幂等、16 例基准 |
| `test_v8_ticket_and_innovations_v2` | 18 | 18 | 0 | ~3.3 s | 11 态工单状态机、模型关闭拦截、口头说明拦截、安全撤销、SHA-256 触发器审计链、项目隔离决策记忆、修订影响图、投稿就绪智能、7 要素可解释卡 |
| `test_v8_round2_full_integration` | 6 | 6 | 0 | ~22.7 s | 全部 Round 2 HTTP GET/POST 接口、HTTP 403 硬门禁、13 步闭环、V7/R1/R2 基准隔离、全部 7 个 Round 2 CLI 子命令 + `v8-benchmark --suite round2` |
| **V8 Round 2 小计** | **47** | **47** | **0** | **37.23 s** | **100% PASS** |
| `test_v8_open_research` + `test_v8_multimodal_figure_v2` + `test_v8_cross_paper_network_v2` + `test_v8_full_integration` | 51 | 51 | 0 | 29.00 s | V8 Round 1 方向 A/B/C 与全栈回归（含 V7 兼容性） |
| `test_v7_full_integration` + `test_v7_multimodal_figure_engine` + `test_v7_cross_paper_evidence` + `test_v7_deep_quality_and_knowledge_space` + `test_v7_security_compliance` + `test_evidence_engine` + `test_cli` + `test_mcp_service` | 84 | 84 | 0 | 104.90 s | V7 / V6 / CLI / FastMCP / 安全合规全量回归 |
| **自动化单测与集成总计** | **182** | **182** | **0** | — | **0 失败、0 错误、0 退化** |

---

## 2. 13 步端到端可复现演示验证（13 / 13 PASS）

- **执行命令**: `python tools\run_v8_round2_demo.py`（于 `v8-worktree/demo/` 目录）
- **实测回执**: `release/V8/validation/v8-round2-demo-receipt.json`
- **结果**: **13 / 13 PASS**（总耗时 `5394.92 ms`，0 次大模型调用，0 次外网请求）：
  - 完整覆盖：导入解析 (4 段) → 学科与主张识别 (`clinical / observational`, 3 主张) → 10 维深层质检 → 动态专家路由 (5 执行 / 2 `not_executed`、`独立性未充分确认`、`majority_vote_used=false`) → 自动建单 (6 张 + 6 张可解释决策卡) → 阅读器定位 → **口头回应拦截 (`verbal_resolved_count=0`)** → 实质修订 + 影响图 (4 段变更 / 3 受影响工单) → 最小必要定向复核 (解决 6 项发现 / 仅重评 4 条规则) → 工单闭环 (3 张已解决) → 证据网络 (11 节点) 与决策记忆 (10 条记录) 更新 → 投稿就绪 (`predicts_acceptance=false`, `acceptance_probability=null`) → Markdown 报告 (3739 字符) 与 SHA-256 审计链 (`valid=true`)。

---

## 3. Playwright 真实浏览器全链路与五视口 E2E 验证（22 / 22 PASS）

- **执行命令**: `python tools\verify_v8_round2_e2e.py`
- **实测回执**: `release/V8/validation/v8-round2-e2e-receipt.json`
- **关键实测结果**:
  - 初始自动运行真实全链路管道生成 6 张工单：**PASS**
  - 阅读器 V3 点击工单定位并高亮段落 + 全文实时搜索命中 `<mark>`：**PASS**
  - 阅读器 V3 测试「仅口头回复」验证硬门禁 (`Resolved=0`)：**PASS**
  - 阅读器 V3 实质编辑自动保存草稿 → 计算修订影响图 → 提交定向复核闭环 (`253.63 ms`)：**PASS**
  - 工单 V2 点击「模拟模型越权关闭」实测返回 `HTTP 403 / model_cannot_close_ticket` + 七要素可解释卡展示：**PASS**
  - 专家工作区展示 `独立性未充分确认`、`not_executed` 跳过理由与 `majority_vote_used: false`：**PASS**
  - 质量驾驶舱展示 10 张独立维度卡片与 `predicts_acceptance: false`：**PASS**
  - **防闪烁核心断言**：跨全部标签与按钮点击后 `.v8w-shell` 外层 DOM 引用完全恒等（零销毁重建）：**PASS**
  - `Ctrl+Shift+F` 全局检索面板打开 + 整页刷新后本地草稿恢复：**PASS**
  - **五视口零水平溢出**：`1440x900 (0px)`、`1280x800 (0px)`、`1024x768 (0px)`、`768x900 (0px)`、`390x844 (0px)`：**5/5 PASS**
  - **运行时洁净度**：0 未预期 JS 控制台报错、0 页面未捕获异常、0 HTTP 5xx：**PASS**
  - **视觉截图人工审计**：已审阅 `release/V8/validation/screenshots_round2/` 下全部关键桌面与移动端截图，发现并修复 390px 窄屏标签栏折行问题后复验通过。
