# 《论衡 LunHeng》V8.0 Round 4.1 — 已知限制与诚实边界终审声明

本文件在 [`../V8_ROUND4_KNOWN_LIMITATIONS.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/V8_ROUND4_KNOWN_LIMITATIONS.md) 基础上，针对 **V8 Round 4.1 最终工程加固与发行认证** 更新每一项尚未解除的外部阻塞、平台边界与认识论边界，确保对外表述 100% 真实、可核查、零夸大。

---

## 1. 外部阻塞与待人工操作事项（不可由自动化越权替代）

| 序号 | 事项 | 当前认证状态 | 真实证据与解除条件 |
|---:|---|---|---|
| 1 | **真实科研人员 User Study V1** | **`Pending User Study`** | 已交付完整 4 文档研究协议、12 项端到端任务清单、匿名 CSV 收集模板与零虚构报告框架（`release/V8-Round4/user_study/`）；当前真实参与者数为 `0`，所有人工可用性指标保持 `null`，待招募真实科研作者实测后填写。 |
| 2 | **异构多模型在线对照评测** | **`Pending External API Credentials`** | 已完成 9/9 适配器契约、10/10 受控故障降级测试与 21/21 pytest；但宿主机仅配置 1 个供应商（MiniMax，历史余额不足返回 HTTP 402），未满足 `>=2` 独立有余额供应商前提。当前实测在线调用 `0` 次、费用 `$0.00`、11 项在线多模型指标全为 `null`。 |
| 3 | **7 份 Agentic Hub 生态资产线上发布** | **`Pending Manual Upload`** | 全部 7 份 ZIP 均已通过隔离沙箱 `7/7 PASS`（`0` 密钥、`0` 本机路径、`0` 缓存残留），索引文档与上传元数据齐备于 `V8_ROUND4_1_HUB_FINAL_INDEX.md`；需团队成员本人登录 `https://agentichub.openjiuwen.com/` 完成上传与审核提交。 |
| 4 | **上游 `openJiuwen-ai/agent-core` PR #3731** | **`OPEN`（CLA 已签；`ci-failed`: `UT测试: FAILED`）** | 经 `2026-12-17T15:14:50Z` 认证只读快照核实，`license/cla` 已于 `2026-12-13` 通过；当前真实阻塞为上游 Bot CI `UT测试: FAILED`（2026-12-18 离线复探因本机网络无法连接 GitHub API 返回 `WinError 10061`，保留最新有效快照）。需作者人工定位上游 UT 失败并补充提交。 |
| 5 | **上游 `openJiuwen-ai/agent-core` PR #3729** | **`OPEN`（已被合入的 `#3753` 替代）** | 上游 `PR #3753` 已于 `2026-12-13` 合入 `develop`（`3bf99eda`）覆盖完全相同的 2 个源码文件；严禁重复提交，建议作者手动关闭 `#3729`。 |
| 6 | **新上游候选贡献 `ToolBudgetAuditRail`** | **`LOCAL_DRAFT_AWAITING_USER_REVIEW`** | 本地补丁、4/4 pytest 测试与 PR 说明草案已完备于 `release/V8-Round4/upstream_contributions/`，严守权限边界未自动推送至远端仓库。 |
| 7 | **Git 远端推送与分支合并** | **`Local Committed Only（待用户审查后决定）`** | V8 Round 4.1 认证提交仅保留在独立分支 `feature/v8-round4-release-readiness`，未自动推送至 GitHub、未合并进 `main`、未触碰 `v7.0.0` 标签。 |

---

## 2. 技术、架构与发行边界

1. **有限离线 Benchmark ≠ 开放世界准确率**：Benchmark V4（48 例）及历史 V7（39 例）/ V8 R1（44 例）/ V8 R2（36 例）用于回归门禁、反作弊校验与精准度基线，**不能外推为开放世界所有学科期刊、扫描版 OCR PDF 或真实同行评审的 100% 准确率**。
2. **离线确定性规则与深度语义的边界**：无在线 LLM 时系统严格运行确定性规则、统计口径校验与结构分析；遇到缺失原始数据、隐含实验假设或跨段落隐晦语义矛盾时，诚实输出 `未报告` / `证据不足` / `需作者确认`，绝不捏造确定结论。
3. **多模态光栅图数值反推精度边界**：光栅图表（PNG/JPEG）提取的数值标注为受分辨率与坐标映射约束的近似估计（5 级溯源体系），不冒充原始实验数据；重度遮挡、3D 渲染图或显微照片可能标记为“无法可靠识别，需人工检查”。
4. **Windows 发行包代码签名与静默快捷方式说明**：
   - 本发行包未采购商业 EV 代码签名证书，外部 Windows 电脑首次运行可能出现 SmartScreen 提示，需配合 `SHA256SUMS.txt` 校验使用。
   - NSIS 静默模式 `/S` 默认安装至用户目录并创建开始菜单项，不强制在用户桌面投放快捷方式图标（交互安装界面可选）。
5. **非 Windows 桌面安装包**：原生便携版 ZIP 与 NSIS 安装程序面向 **Windows 10/11 x64**；macOS 与 Linux 环境通过源码/CLI/MCP/Docker 运行。
6. **单机本地安全边界**：默认仅监听 `127.0.0.1`，面向单用户科研工作站，不包含多租户账号体系或公网 TLS 终结；公网共享部署须由管理员前置认证反代。
7. **Git 大文件存储策略**：约 `199.85 MB` 的便携 ZIP 与 `180.02 MB` 的 NSIS 安装程序超过 GitHub 单文件 `100 MB` 限制，因此保留在本地 `release/V8-Round4/windows_release/` 并全部登记于 `SHA256SUMS.txt` 与 `v8-round4-release-manifest.json`，通过 `.gitignore` 避免阻塞后续 `git push`（推荐作为 GitHub Release Assets 附件上传）。
8. **绝对不替代人类科研责任**：系统不输出录用概率、不编造思维链、不允许模型自动关闭工单 / 审批长任务 / 晋升规则 / 写入生产经验，所有高风险决策均强制由人类作者本人确认并记入防篡改 SHA-256 审计链。
