# 《论衡 LunHeng》V8.0 Round 4.1 — Final Hardening & Certification Release Notes

- **认证基线**：分支 `feature/v8-round4-release-readiness`（基于 V8 Round 3 `37ec5ae17449f63dd8b80a968c1ae57443c8baf3` 演进）
- **认证日期**：`2026-12-18`
- **认证范围**：在 Round 4 功能研发基础上完成实机 Windows 11 发行验收、真机强杀进程 SQLite WAL 恢复、Benchmark V4 独立反作弊审计、112 套件 / 1,252 用例全仓库跨版本回归、安全卫生清理与全量 SHA-256 封签。

---

## Round 4.1 关键工程加固记录

1. **根治 Windows 打包独立运行 `studio-sdk` 缺失**：修补 `demo/prototype/privacy_logging.py` 自动挂载与优雅降级，并在 V8 独立打包脚本中向 `runtime/python313._pth` 注册 `studio-sdk`，确保命令行直启与原生 `论衡.exe` 均零报错。
2. **根治 NSIS 卸载程序目录残留 `projects.sqlite3`**：修复 `long_task_center_v4.py` 与 `v8_api_bridge.py` 4 处 `evaluate_submission_readiness_v2` 的 `venue_db_path` 透传，实现程序目录 `0` SQLite 写入与卸载后 `remaining_program_files: []`。
3. **补强 WorkSwarm 运行时自动探测**：升级 `demo/prototype/jiuwen_swarm.py` 的 `_python()`，自动发现打包版 `runtime/python.exe` 与跨 Git worktree 上级 `demo/.workswarm-venv`，消除无环境变量时误报未安装的问题，并让全量 112 套回归达到 **0 SKIP**。
4. **验证并封签核心认证指标**：
   - 全仓库回归：**112/112 套件、1,252/1,252 用例 PASS（0 FAIL / 0 SKIP / 0 ERROR）**
   - Windows 11 实机验收：**Suite A + Suite B + Suite B.2 + Suite C 全部 PASS**（含中文空格路径、卸载零残留、重装读旧数据、`26,884` 条目 0 泄露）
   - 长期任务真机强杀恢复：PID `50912 → 77140`，`PRAGMA integrity_check=ok`，`duplicate_executions=0`
   - Benchmark V4 独立反作弊审计：**48/48 PASS**，0 case-ID 硬编码，4 份 V3 冻结基准 SHA-256 完整
   - 安全加固 **13/13 PASS**，性能 **10/10 低于 P95 阈值**，35s 并发压测 **1,634 请求 0 错误**，Playwright 6 标签 × 5 视口 **19/19 PASS**
   - 7 套 Agentic Hub 资产洁净沙箱 **7/7 PASS**（待人工登录上传）

## 严格透明声明（绝不越权或虚报）

- **真实用户研究**：`Pending User Study`（0 位真实参与者，模板与协议齐全）。
- **在线异构多模型对比**：`Pending External API Credentials`（0 次在线付费调用、`$0.00` 费用、11 项在线指标为 `null`）。
- **openJiuwen Agentic Hub 7 套资产**：`Pending Manual Upload`（已备齐上传顺序与官方赛事群 `@钟智茵` 催审模板）。
- **上游 GitHub PR**：`#3731` 已签 CLA 但上游 `UT测试: FAILED`；`#3729` 已被合入 `#3753` 替代建议关闭；新补丁 `ToolBudgetAuditRail` 为本地审阅态未自动推送。
- **V7.0.0 历史封版资产**：永久不可变，未做任何改动。
