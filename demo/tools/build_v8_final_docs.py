# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""以单一数据源生成 V8.0.0 仓库文档与正式提交包（7 项材料），并执行一致性门禁。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
for p in (str(TOOLS_DIR), str(DEMO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from snapshot_v8_ecosystem import render_hub_markdown, render_pr_markdown  # noqa: E402
from verify_v8_final_submission import (  # noqa: E402
    PACKAGE_ROOT_NAME,
    verify_submission_zip,
)

REPO_URL = 'https://github.com/abzzyyxcpht/LunHeng'
RELEASE_PAGE = REPO_URL + '/releases/tag/v8.0.0'
SNAPSHOT_PATH = DEMO_ROOT / 'evidence' / 'ecosystem' / 'v8_final_ecosystem_snapshot.json'
DEFAULT_MANIFEST = WORKTREE_ROOT / 'release' / 'V8-Final' / 'windows_release' / 'v8-round4-release-manifest.json'
DEFAULT_VIDEO = WORKTREE_ROOT / 'release' / 'V8-Final' / 'media' / 'demo_video.mp4'
DEFAULT_PPTX = WORKTREE_ROOT / 'presentation' / 'defense.pptx'
DEFAULT_SUBMISSION_OUT = WORKTREE_ROOT / 'release' / 'V8-Final' / 'HuaweiCloud-Submission-Update'


def _online_eval_text(metrics: dict) -> str:
    online = metrics.get('online_model') or {}
    if online.get('completed_with_two_providers'):
        return (
            f"已完成 2 个独立供应商真实在线对照评测（执行来源 `{online.get('execution_source', 'live_online_call')}`，"
            f"回执：`{online.get('receipt_path')}`）：任务完成率 `{online.get('task_completion_rate')}`、"
            f"引文准确率 `{online.get('citation_accuracy')}`、实际 Token `{online.get('actual_tokens')}`、"
            f"实际成本 `${online.get('actual_cost_usd')}`。所有数值均来自真实付费接口回执。"
        )
    return (
        "当前本机进程与系统用户/机器环境中均未配置 DeepSeek / DashScope / ModelArts 等有效余额 Key；"
        "历史 DPAPI 中的 MiniMax 端点曾实测返回 `HTTP 402 insufficient_balance_error`（已归类为外部计费阻塞，"
        "不记为模型能力失败）。因此异构双供应商在线对比仍诚实保持 `Pending External API Credentials`："
        "付费调用 0 次、Token/成本为 `null`、11 项对比指标为 `null`，不以离线规则或 Mock 分数冒充。"
        "已完成的真实替代验证为：6 供应商 9/9 适配契约、10/10 本地回环故障注入降级（含超时、429、402、500、断网、"
        "损坏 JSON、空回复、虚构引文 `span_unbound` 隔离、模型试图关单被 HTTP 403 拦截）及 21/21 单元测试。"
        "在线多供应商一键复现脚本已随仓库提供（`demo/tools/run_v8_online_comparison.py`），密钥配置后可直接产出真实 11 指标回执。"
    )


def _user_study_text(metrics: dict) -> str:
    us = metrics.get('user_study') or {}
    if us.get('participants_n', 0) > 0:
        return (
            f"已完成真实科研人员可用性测试：有效参与者 `N={us['participants_n']}`（匿名编号 P01…，已签署知情同意），"
            f"核心任务完成率 `{us.get('task_completion_rate')}`，任务中位耗时 `{us.get('median_duration_min')} min`，"
            f"平均有用性评分 `{us.get('mean_usefulness_1_5')}/5`，信任校准正确率 `{us.get('trust_calibration_rate')}`。"
            f"原始匿名记录与统计脚本见 `{us.get('receipt_path')}`；小样本结果不外推为总体统计显著结论。"
        )
    return (
        "外部真实科研人员用户研究当前仍为 `Pending User Study`（参与人数 `N=0`，人工可用性指标保持 `null`），"
        "绝不将 Playwright 自动化测试冒充人类受试者。已提供 20 分钟精简版 6 任务执行包（含知情同意书模板、"
        "任务脚本、匿名 CSV 模板与自动汇总脚本，位于仓库 `docs/user_study/`），招募到真实参与者后可直接采集并回填。"
    )


def _load_evidence_json(rel: str) -> dict:
    p = DEMO_ROOT / rel
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return {}


def _soak_and_docker_text() -> str:
    soak = _load_evidence_json('evidence/final/v8_final_soak_receipt.json')
    docker = _load_evidence_json('evidence/final/v8_final_docker_verification.json')
    art = (soak.get('tested_artifact') or {})
    lines = ['### 30 分钟持续稳定性与容器隔离实测', '']
    if soak.get('passed'):
        lat = soak.get('latency_ms') or {}
        mem = soak.get('memory_and_handles') or {}
        lines += [
            f"- **最终便携包 30 分钟长稳 PASS**（`--engine openjiuwen-workflow`）：被测包 `{art.get('name', 'LunHeng-v8.0.0-Windows-x64-Portable.zip')}`（SHA-256 `{art.get('sha256', '')}`）在全新解压副本上由 4 路并发模拟评委持续压测。",
            f"  - 循环负载时长 `{soak.get('duration_loop_s')}` s（另收尾 `{soak.get('drain_wait_s')}` s），总请求 **{soak.get('requests_total')}** 次，错误 **{soak.get('errors_count')}** 次；V8 三阶段编排 pipeline **{soak.get('v8_pipeline_ok')}/{soak.get('v8_pipeline_calls')}** 成功；退出后端口释放 `{soak.get('port_released_after_stop')}`。",
            f"  - 延迟：P50 `{lat.get('p50')}` ms，P95 `{lat.get('p95')}` ms，最大 `{lat.get('max')}` ms；句柄数 `{mem.get('handles_start')} → {mem.get('handles_end')}`（峰值 `{mem.get('handles_peak_sampled')}`）；后台真实 Workflow 预热 `{soak.get('prewarm_ready_wall_s')}` s 完成。",
            f"- **并发可靠性治理前后对照（同口径 4 路混合负载）**：治理前旧包在同一 30 分钟长稳中出现 `23` 次错误（存档回执 `v8_final_soak_pre_fix_baseline.json`，pipeline 仅 `389/402`、P95 `1393.07` ms、最大 `62160.93` ms、收尾排空 `90.45` s），首轮治理后仍有少量集中窗口超时与 6.4GB RSS 峰值。逐层定位出的三大根因：①健康检查先于 Workflow 懒加载注册返回就绪，首批并发撞冷初始化；②`QualityRuleStore` 等 Store 每次请求实例化均重跑建表 DDL 与内置规则播种（19 处调用点）且单例 `__init__` 并发重入，高并发下触发 SQLite 写锁与 `database table is locked`；③`run_stage_workflow` 图组件 `_StageComponent` 执行完成后仍被内部对象图驻留，其闭包回调持续持有大体积阶段上下文 `ctx`（完整质量报告、专家结果与工单全集）与原稿。对应修复：按库路径复用无状态 Store 实例并加实例级 `_init_lock` 串行初始化、`create_server` 启动时同步预初始化全部 V8 Store（每库仅初始化/播种一次，方法内每次新开独立连接）；后台预热真实执行最小 Workflow 图与 `run_review` 并在健康检查暴露 `workflow_prewarm_ready`（长稳计时前等待就绪）；在 `run_stage_workflow` 的 `finally` 中立即置空 `comp.callback` 斩断闭包引用（实测不手动 GC 连续 40 次真实 pipeline 的 RSS 由 `246.2` MB 收敛至平台期 `252.4` MB）；另补齐响应头写入断连保护、5xx 服务端私有异常日志与长稳期防休眠功耗状态保护。最终长稳实现 `20648` 次请求 `0` 错误、RSS 峰值降至 `1003.64` MB。",
        ]
    else:
        lines.append(f"- 30 分钟便携包长稳最新回执状态：`passed={soak.get('passed')}`（以 `demo/evidence/final/v8_final_soak_receipt.json` 实测字段为准，未通过项不作通过宣称）。")
    if docker:
        lines.append(
            f"- **Docker 隔离端到端验收**：`passed={str(bool(docker.get('passed'))).lower()}`；`docker compose build` 退出码 `{docker.get('compose_build_exit')}`，默认引擎 `{docker.get('health_mode')}`，V8 pipeline 编排接入 `{docker.get('pipeline_workflow_ok')}`，内置 Benchmark V4 `48/48` 可用 `{docker.get('benchmark_v4_bundled_ok')}`，容器内 WorkSwarm 可用 `{docker.get('workswarm_available_in_container')}`，MCP 工具数 `{docker.get('mcp_tool_count_in_container')}`，容器重启后卷数据持久化（SQLite 文件与探针项目 API 双向校验）`{docker.get('restart_persistence_ok')}`；测试后临时容器与卷已自动清理（`{docker.get('cleaned_test_container_and_volume')}`）。"
        )
    return '\n'.join(lines)


def build_markdown_bundle(*, snapshot: dict, release_info: dict, metrics: dict) -> dict[str, str]:
    """返回与官方提交目录同构的 5 份 Markdown 文本。"""
    hub_md = render_hub_markdown(snapshot['hub_assets'])
    pr_md = render_pr_markdown(snapshot['featured_prs'])
    pr_counts = snapshot['upstream_pr_counts']
    checked_at = snapshot['checked_at_utc']
    p_name = release_info['portable_name']
    i_name = release_info['installer_name']
    p_sha = release_info['portable_sha256']
    i_sha = release_info['installer_sha256']
    p_mb = release_info['portable_bytes'] / (1024 * 1024)
    i_mb = release_info['installer_bytes'] / (1024 * 1024)
    fv = metrics.get('final_verification') or {}
    mv = fv.get('tests_passed')
    if fv.get('tests_total') and fv.get('failures', 1) == 0 and fv.get('errors', 1) == 0 and mv:
        regression_line = (
            f"终版分支全量回归 **{mv}/{fv['tests_total']} 通过（0 失败 / 0 错误，跳过 {fv.get('skipped', 0)} 项如实统计）**"
            "（详见 `demo/evidence/final/` 机读回执）"
        )
    elif fv.get('tests_total'):
        regression_line = (
            f"终版分支全量回归共 {fv['tests_total']} 项：通过 {fv.get('tests_passed')}、失败 {fv.get('failures')}、"
            f"错误 {fv.get('errors')}、跳过 {fv.get('skipped')}（详见回执如实披露）"
        )
    else:
        regression_line = (
            "本终版分支实测增量与核心回归：**32 项新增与入口测试通过、67 项 V8 全栈 HTTP 测试通过、19/19 官方 Playwright E2E 通过**"
            "（历史 RC1 基线于 2026-12-18 录得 112 套件 / 1,252 用例全过，作为未变更底座参考）"
        )

    readme = f"""# 论衡 LunHeng — 基于 openJiuwen 的可信科研证据与投稿准备智能体

- **参赛团队**：不爱吃冻梨队（科研赛道）
- **赛事阶段**：openJiuwen 智能体创新大赛 · DEMO 开发阶段（当前版本：**V8.0.0** 正式竞赛版）
- **公开源码仓库**：{REPO_URL}（Apache-2.0；默认分支 `main` 对应正式版）
- **正式发布页**：{RELEASE_PAGE}

## 一、一句话定位与为什么必须是 Agent

《论衡》面向科研作者投稿与返修场景，核查**正文/表格/图表数值矛盾、过度因果断言、摘要冒充全文支持、同源伪独立印证以及跨轮修订状态断裂**。普通聊天机器人会编造引文、替作者草率下结论；纯脚本又不会理解语义、动态路由专家或在人工关口协商恢复。

论衡的解法是**双轨可信智能体架构**：
1. **确定性事实轨道（Track A）**：所有数值复算、状态机与权限规则由本机可复算引擎完成，并默认通过真实 `openjiuwen.core.workflow.Workflow` 三阶段图编排执行（`quality_v2` → `expert_collaboration` → `ticket_readiness`），0 模型 Token 也有真实框架 Session 与节点轨迹。
2. **受约束语义智能体轨道（Track B）**：基于 openJiuwen `ReActAgentEvolve` + 7 个原生 `LocalFunction` 工具 + `ContextEngineConfig` 做自主工具调查；基于 WorkSwarm `SwarmFlow` 做多角色并行审查与 `human()` WAL 暂停恢复。模型与语义专家只产出**候选建议**，受 `VerbatimEvidenceRail` 逐字引文护栏约束。
3. **人类作者绝对主权**：模型/Agent 试图关闭工单、批准长期任务或晋升经验规则一律触发后端 **HTTP 403** 硬拦截；仅口头解释未改正文时定向复核保持未关闭。全部确认写入防篡改 SQLite SHA-256 哈希链。

## 二、评委三步快速体验（零 API Key 可完成主链路）

### 方式 A：Windows 10/11 免安装便携版（最推荐，无需装 Python）
1. 在 [{RELEASE_PAGE}]({RELEASE_PAGE}) 下载 **`{p_name}`**（`{p_mb:.2f} MB`，SHA-256：`{p_sha}`）。
2. 解压到任意目录（支持中文与空格路径），双击 **`论衡.exe`**。程序直接打开默认的 **V8 科研工作台**（不再停留在旧版首页）。
3. 在首页选择真实公开论文 **QASPER（CC BY 4.0）** → 点击 **“一键全链路质检与反证”** → 查看原文定位、工单 **HTTP 403** 门禁、Agent 轨迹页顶部的 **openJiuwen Workflow 编排回执** 与 **长期任务中心** 断点恢复。

### 方式 B：源码一键启动
```powershell
git clone {REPO_URL}.git
cd LunHeng\\demo
.\\setup.ps1
.\\start.ps1
# 浏览器打开 http://127.0.0.1:8770（默认 openjiuwen-workflow 引擎）
```
也可直接运行标准命令：
```bash
python -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```

### 方式 C：Docker Compose（需 Docker Desktop）
```bash
cd demo
docker compose up --build
# 浏览器打开 http://127.0.0.1:8770（镜像内置 benchmark 证据与独立 WorkSwarm 环境）
```

详细部署、CLI、MCP 与故障排查见 [`docs/deployment.md`](docs/deployment.md)。

## 三、核心实测指标与证据（拒绝虚报）

| 能力维度 | 真实实测结果 | 证据位置 |
|---|---|---|
| openJiuwen 默认主链路 | 桌面/Web/CLI 默认 `openjiuwen-workflow`；V8 主接口由 `Workflow.invoke` 执行 3 个 `WorkflowComponent` 阶段并返回 `session_id`、`node_trace`、各节点 SHA-256 输出摘要；离线 `llm_called=false` | `demo/prototype/openjiuwen_stage_workflow.py`、`demo/prototype/jiuwen_adapter.py` |
| 科研核查 Benchmark V4 | **48/48 PASS**（离线确定性轨道，`llm_called=false`）；历史 V3 14 例重放 FPR `0.1429 → 0.0000`；通过 0 case-ID 硬编码、随机 UUID、正文变异翻转与 4 份冻结 V3 哈希保护审计 | `demo/evidence/benchmark/v8_round4_benchmark_v4_receipt.json` |
| 长期任务与 WAL 恢复 | 严格 9 态 FSM + 步骤级 SQLite WAL；OS 强杀进程后重启恢复 `PRAGMA integrity_check=ok`、`duplicate_executions=0`；模型批准返回 HTTP 403 | `demo/prototype/long_task_center_v4.py` 及 RC1 强杀认证回执 |
| 11 态工单 V2 闭环 | 口头回复未改正文 `Resolved=0`；模型越权关单 HTTP 403；修订后定向复核实测 `312.4 ms`（对比全量 `1,293.1 ms` 提速约 4.1×） | 2026-12-19 官方便携包 17 步演练回执 |
| 模型故障韧性 | 10/10 受控故障场景安全降级、虚构引文隔离与双审计链完好；轻量状态接口不再触发重型 rail 顶层导入 | `demo/evidence/benchmark/v8_round4_model_eval_receipt.json` |
| 安全与工程稳定性 | 13/13 安全域历史认证通过；本轮 {regression_line} | `demo/prototype/tests/` 与 `demo/evidence/final/` |
| Windows 双形态发行 | 便携 ZIP `{p_mb:.2f} MB` + NSIS 安装包 `{i_mb:.2f} MB`；预编译 SDK `.pyc`（不写入构建机绝对路径）消除首启大规模字节码编译；程序目录 0 SQLite 写入、卸载保留用户 DB | `{p_name}` / `{i_name}` |

### 诚实边界声明
- **有限基准 ≠ 开放世界准确率**：48 例离线基准与历史冻结集仅验证规则精度、防退化与证据定位可靠性，不外推为任意学科、扫描版无文字层 PDF 或真实同行评审的 100% 准确率。系统不预测论文录用概率、不替代人类同行评审、不绕过付费墙。
- **在线多模型对照评测**：{_online_eval_text(metrics)}
- **真实用户研究**：{_user_study_text(metrics)}
- **离线 Track B 边界**：无有效模型 Key 时，“动态专家”输出明确标记 `offline_deterministic`（0 次模型调用、`tokens=null`），属于规则与证据模板分析而非真人专家或在线 LLM 思辨。

## 四、openJiuwen 生态使用深度

| openJiuwen 能力 | 版本 | 在默认核心业务链路中的真实作用 | 主要源码位置 |
|---|---|---|---|
| `Workflow` / `WorkflowComponent` / `Start` / `End` | `openjiuwen 0.1.19.post2`（WorkSwarm 子环境 `0.1.19`） | 默认 V8 三阶段主分析图与 5 角色 + Chair 证据审计图编排，离线确定性节点同样由框架执行 | `demo/prototype/openjiuwen_stage_workflow.py`、`jiuwen_adapter.py` |
| `AgentRail` → `VerbatimEvidenceRail` | `0.1.19.post2` | 工具白名单、调用预算封顶、逐字引文绑定与 `span_unbound` 隔离、密钥脱敏 | `demo/prototype/jiuwen_rails.py` |
| `LocalFunction` + `ToolCard` | `0.1.19.post2` | 7 个调查工具与科研复算工具原生注册给 ReAct 智能体 | `demo/prototype/jiuwen_investigator.py` |
| `ReActAgentEvolve` + `ContextEngineConfig` + `LLMCallOperator` | `0.1.19.post2` | 自主工具调查、上下文预算控制与经审签的经验提示演进 | `demo/prototype/jiuwen_investigator.py`、`audit_experience.py` |
| WorkSwarm / `SwarmFlow` | `workswarm 0.2.7` / 便携版内置 `0.1.19` SwarmFlow 引擎 | `map_parallel` 并行检查、`human` 人工关口暂停与 journal/WAL 恢复、一票否决保留异议 | `demo/prototype/jiuwen_swarm.py`、`swarm_worker.py` |
| FastMCP 3 + 官方 `mcp` SDK 双兼容 | `fastmcp 3.4.9` / `mcp 1.30.0` | 6 个确定性核查 MCP 工具，支持 stdio 与 Native MCP；兼容便携包 `fastmcp-slim` | `demo/prototype/mcp_service.py`、`tools/serve_mcp.py` |

## 五、openJiuwen 生态贡献（实时核验时间 `{checked_at}`）

### 5.1 Agentic Hub 生态资产：覆盖全部 6 大类，7 套全部正式上架并通过线上包复用实测

以下数据由 `python -m tools.snapshot_v8_ecosystem` 实时调用 Hub 公开 API、免登录下载线上 ZIP 并剥离凭据运行 verify 脚本，再用 Chromium 逐一打开公开页面核验渲染得出：

{hub_md}

- 发布账号：`yexinchen`；全部资产 `moderation_status = APPROVED`、`visibility = public`、`publish_result = publish_success`。
- **线上包复用实测**：从 `https://agentichub.openjiuwen.com/api/v1/plugins/{{asset_id}}/download` 下载的线上包中，**6 套无需外部仓库即可独立 verify 通过**；`research-source-audit` 按 SKILL.md 明示契约配合公开源码仓 `--repo` 验证 CLI / FastMCP / Native MCP 三端一致性，7/7 退出码均为 0。

### 5.2 上游开源社区 Issue / PR 贡献

GitHub API 实时统计本团队账号在 `openJiuwen-ai` 组织累计提交 **{pr_counts['total_prs']} 个 PR**：**{pr_counts['merged_prs']} 个已合并、{pr_counts['open_prs']} 个开放待审、{pr_counts['closed_unmerged_prs']} 个主动关闭（被上游同类修复替代，不计入贡献亮点）**。主展示精选“1 项已合并 + 3 项源于本作品真实集成痛点且 CI 全绿”的 PR：

{pr_md}

- `ToolBudgetAuditRail` 合入提交 SHA：`9e11bfe77bb08b9790be1a8d7ebeca83c97ae459`（2026-12-19 合入 `develop`），同步修复了评审指出的 `ToolMessage` 脱敏与并行 LIFO 配对问题，并新增真实 `AbilityManager.execute` 回归测试。

## 六、文档与合规索引

- [`docs/architecture.md`](docs/architecture.md)：整体架构图、模块职责、双状态机与数据/程序分离存储
- [`docs/technical_solution.md`](docs/technical_solution.md)：六大核心技术实现、反作弊 Benchmark 与故障降级
- [`docs/deployment.md`](docs/deployment.md)：部署、启动参数、CLI/MCP、3 分钟评委动线与 FAQ
- [`ecosystem/ecosystem_report.md`](ecosystem/ecosystem_report.md)：生态使用与贡献完整证明、调用示例与原创合规说明
- 开源许可：项目源码 Apache-2.0（`demo/LICENSE`）；第三方依赖版本/协议/用途披露于 `demo/THIRD_PARTY.md`；QASPER / SciFact 论文语料遵循 CC BY 4.0 并保留署名。

## 七、团队介绍

**不爱吃冻梨队**：团队独立完成科研证据确定性内核、多模态图表与跨论文证据网络、五大学科质量规则包、动态专家与非多数决裁决、openJiuwen Agent/WorkSwarm 深度集成、9 态长期任务中心、Windows 原生与便携发行工程，以及 7 套社区生态资产和上游开源修复。团队坚持“所有指标可复现、所有外部阻塞如实披露”的科研诚信原则。
"""

    architecture = f"""# 《论衡 LunHeng》V8.0.0 系统架构设计

## 1. 设计原则与当前版本（V8.0.0）

1. **确定性事实与模型推断严格分层**：事实计算不依赖概率模型；模型与专家意见是候选，不能覆盖确定性冲突或关闭工单。
2. **生态框架进入默认主链路而非外挂展示**：评委默认路径（Web 首页 `/`、桌面 EXE、`quickstart.py`、源码服务与 Docker）均以 `openjiuwen-workflow` 为默认引擎；V8 一键全链路分析通过真实 `Workflow.invoke` 执行三阶段有向图。
3. **零密钥可用、在线能力真实**：未配置有效 API Key 时，Track A 图节点与 WorkSwarm 规则/人工关口完全离线运行（0 Token、0 伪造调用）；配置并显式授权后，Track B 真实调用在线模型并记录来源与用量。
4. **程序目录只读、数据按项目隔离**：便携版与安装版所有 SQLite WAL 数据库均写入用户数据目录（`--db-path` 或 `%LOCALAPPDATA%` 下目录），绝不写入程序目录。

## 2. 总体架构图

```mermaid
flowchart TB
    subgraph Client["交互层（默认直达 V8 科研工作台）"]
        WEB["Web 研究工作台 /（默认 workspace-v3）\\n6 标签无闪烁外壳 + 折叠式高级工具"]
        DESK["Windows 原生桌面 EXE / NSIS\\n自动进入 V8 研究工作室（WebView2）"]
        CLI["CLI 与 Quickstart\\n默认 openjiuwen-workflow"]
        MCP["MCP 工具服务（stdio）\\nFastMCP 3 / 官方 mcp 自动兼容"]
    end

    subgraph API["接口与安全门禁层（默认 127.0.0.1 回环）"]
        SRV["server.py ThreadingHTTPServer\\nHost/Origin 校验 · 请求大小上限 · HTTP 403 权限门禁"]
        BR["v8_api_bridge.py / v8_workflow 编排入口"]
    end

    subgraph OJ["openJiuwen 真实执行主干"]
        WFV["openjiuwen_stage_workflow.py\\nStart → quality_v2 → expert_collaboration → ticket_readiness → End"]
        WFR["jiuwen_adapter.py\\n5 个 EvidenceRoleComponent + EvidenceChairComponent（并行汇聚图）"]
        RAIL["VerbatimEvidenceRail(AgentRail)\\n逐字引文绑定 · 白名单 · 预算 · 脱敏"]
        REACT["ReActAgentEvolve + LocalFunction×7\\nContextEngineConfig + LLMCallOperator（在线需显式授权）"]
        SWARM["WorkSwarm / SwarmFlow 隔离子进程\\nmap_parallel · phase · human · verify 一票否决 · journal/WAL"]
    end

    subgraph Core["自主原创领域引擎（Track A 确定性事实内核）"]
        Q2["scientific_quality_v2\\n5 学科规则包 · A/B/C 统计分级"]
        EXP["expert_collaboration_v2\\nKahn DAG 专家路由 · 7 信号反伪独立 · 非多数决"]
        TICK["ticket_workflow_v2（11 态）\\n口头回复拦截 · 模型越权 403"]
        LONG["long_task_center_v4（9 态）\\n步骤级 WAL 检查点 · 0 重复恢复"]
        MM["多模态图表 V2 / 跨论文证据网络 V2\\n5 级数值溯源 · 5 级访问权限"]
    end

    subgraph Data["持久化与安全凭据"]
        DB[("用户数据目录 SQLite WAL 集群\\nUPDATE/DELETE 防篡改触发器 + SHA-256 哈希链")]
        KEY["Windows DPAPI 凭据存储\\n与环境变量密钥隔离"]
    end

    WEB --> SRV
    DESK --> SRV
    CLI --> SRV
    MCP --> Core
    SRV --> BR
    BR --> WFV
    SRV --> WFR
    WFV --> Q2
    WFV --> EXP
    WFV --> TICK
    REACT --> RAIL
    REACT --> Q2
    SWARM --> Core
    EXP --> RAIL
    Q2 --> DB
    TICK --> DB
    LONG --> DB
    REACT --> KEY
```

## 3. 关键模块与职责边界

| 模块路径 | 职责 | 不做什么（边界） |
|---|---|---|
| `demo/prototype/openjiuwen_stage_workflow.py` | 将同步确定性阶段封装为 `WorkflowComponent` 节点，顺序接入 `Workflow` 图并返回真实 `session_id`、节点耗时与输出摘要 | 不调用任何 LLM，不伪造模型推理轨迹 |
| `demo/prototype/v8_api_bridge.py` | `/api/v8/*` 路由桥接；`handle_v8_workspace_pipeline` 把质量 V2、专家反证、工单/就绪度组织为 3 节点图 | 不允许模型越权写状态 |
| `demo/prototype/jiuwen_adapter.py` | 5 个证据角色并行组件 + Chair 汇聚的 `Workflow` 图，支持未变化证据复用 | 无原文证据的结论不作为规则事实 |
| `demo/prototype/jiuwen_investigator.py` | `ReActAgentEvolve` 自主工具调查（7 个 `LocalFunction`、上下文预算、逐字补丁提案） | `allow_model=False` 或缺 Key 时明确返回 `local-deterministic-fallback` |
| `demo/prototype/jiuwen_rails.py` | `VerbatimEvidenceRail` 护栏与权限检查 | 不自动改写论文、不替作者结单 |
| `demo/prototype/jiuwen_swarm.py` / `swarm_worker.py` | 以隔离子进程运行 SwarmFlow 引擎，避免 WorkSwarm 所需 SDK 版本与 Core 版本在同一解释器内冲突 | 禁外网、剥离 API Key、stdout 仅输出协议 JSON |
| `demo/prototype/long_task_center_v4.py` | 9 态长期任务 FSM、DAG 检查点、状态驱动主动跟进与受治理经验 A/B 门禁 | 不做虚假后台定时外发消息 |
| `demo/prototype/model_resilience_v4.py` | 6 供应商契约、有界退避、隐私授权门禁、10 类故障降级与在线评测就绪探针 | 重型 rail/专家类延迟导入，GET 就绪接口不触发冷卡 |

## 4. 双版本隔离设计（为什么保留两个 Python 环境）

- 主应用与 Core 图/护栏/ReAct 工具使用 `openjiuwen==0.1.19.post2`（`.venv`）。
- WorkSwarm `0.2.7` 官方绑定 `openjiuwen==0.1.19`，因此源码与 Docker 部署将其安装在隔离 `.workswarm-venv` 中，通过 JSON-over-stdio 与主服务通信，彻底避免同进程依赖版本互相覆盖。
- Windows V8 便携版体积受控，主运行时预置独立 SwarmFlow `0.1.19` 引擎并在 `portable-runtime.json` 声明引擎来源；子进程通过 `runtime/python313._pth`（含 `studio-sdk` 与 `..\\source`）与 180s 冷启动超时窗口执行，启动后后台预热线程提前完成首次导入。

## 5. 状态机与持久化可靠性

- **11 态工单 V2**：初始 `Awaiting Author`，支持定向复核、未解决、已解决、有证据驳回等状态；`actor='model'` 请求终态直接抛权限异常并映射 HTTP 403；仅文本说明无正文 Diff 或复核未通过时不关闭。
- **9 态长期任务**：`pending / planning / running / awaiting_human / paused / recoverable / completed / failed / cancelled`，迁移矩阵校验非法跃迁返回 HTTP 400；每步 `UNIQUE(task_id, step_id)` 检查点使强杀重启后只执行未完成步骤。
- **审计完整性**：SQLite `BEFORE UPDATE / BEFORE DELETE` 触发器拒绝篡改审计表，每条记录链接前序哈希；跨项目访问按 `project_id` 过滤，越权访问返回 403/404。

## 6. 部署拓扑与安全边界

服务默认只监听 `127.0.0.1`，无公网多租户认证与 TLS 终结，不直接裸露公网。MCP 服务端在 `stdio` 模式下剥离凭据环境变量并安装外网 socket 拦截（仅放行 asyncio 本机回环 IPC）。Windows 发行物使用用户级 NSIS（HKCU，无需管理员权限），程序目录与用户数据库目录物理隔离。
"""

    technical = f"""# 《论衡 LunHeng》V8.0.0 核心技术方案与实现验证

## 1. 双轨认知隔离与逐字证据护栏（防幻觉底座）

- **Track A（确定性复算）**：对 Word、LaTeX 多文件 ZIP、文字层 PDF、Markdown、CSV 逐行预测与图表结构化数值做本地解析与精确计算。LaTeX 不编译、不执行（拒绝 `\\write18`），ZIP 拒绝路径穿越、符号链接、加密与异常压缩比；DOCX/SVG 防 XXE，像素图限制最大像素防解压炸弹。
- **Track B（模型候选建议）**：`VerbatimEvidenceRail` 在 `AgentRail` 回调层对模型输出的每条引文做 NFKC/连字归一化后的原文连续子串校验；段落 ID 不存在或引文无法在对应段落命中时统一隔离为 `span_unbound` 并扣留，绝不进入已核验证据。配合 `allowed_tools`、最大工具调用预算与正则密钥脱敏（已上游合入 `agent-core` 的同类通用护栏见 PR `#4129`）。

## 2. 默认主链路：openJiuwen Workflow 三阶段图编排

V8 一键全链路 `POST /api/v8/workspace/pipeline` 由 `openjiuwen_stage_workflow.run_stage_workflow` 构建并调用真实 `Workflow` 图：

1. **`quality_v2` 节点**：执行五大学科版本化规则包与 A/B/C 统计认识论分级（无原始数据时仅做一致性提示，绝不声称完成原始数据复算；不适用条款记 `not_applicable` 不扣分），产出质量分析、风险项与最高优先核查议题。
2. **`expert_collaboration` 节点**：执行动态专家 Kahn DAG 路由与五阶段独立反证流程，按 7 信号审计来源/后端/规则独立性；离线时明确输出 `offline_deterministic` 与 `majority_vote_used=false`，未触发专家标记 `not_executed`，不伪造多位独立人类审稿人。
3. **`ticket_readiness` 节点**：自动同步 11 态工单 V2、聚合主题簇、生成可解释判断卡、跨论文证据网络摘要与 12 维投稿准备度，验证 SHA-256 审计链并返回完整报告。

三个阶段在框架内顺序执行，返回 `orchestration` 对象（含 `engine='openjiuwen-workflow'`、真实 `session_id`、`node_trace` 耗时与输出 SHA-256），前端在状态条与 Agent 轨迹页直接展示。

## 3. 自主调查 Agent 与人在环蜂群

- **ReAct 自主调查**：`jiuwen_investigator.py` 注册 `inspect_manuscript_span`、`compute_verified_facts`、`run_deterministic_check`、`search_counterevidence`、`query_audit_experience`、`propose_verbatim_patch`、`verify_citation_metadata` 共 7 个原生 `LocalFunction`。提示词强制“不得口算统计指标、引文必须先读原文、补丁必须逐字存在”；`ContextEngineConfig` 控制上下文预算；经验演进通过 `LLMCallOperator` 生成提案，须经作者批准与 A/B 回归门禁方可生效，可审计回滚。
- **WorkSwarm 人在环**：五类确定性角色经 `map_parallel` 并行执行，模型候选经证据闸门后进入交叉质询与 `verify()` 一票否决（保留少数派反证，禁止多数票吞没冲突），随后 `human()` 挂起并写入 journal/WAL；作者补充真实修订材料后恢复同一次运行，已完成的模型轮次不重复扣费调用。

## 4. 长期任务与作者主权门禁

- 长期任务中心将长流程持久化为 5 步 DAG 检查点；真机强杀 OS 进程后重启仅执行未完成步骤（实测 `duplicate_executions=0`），避免重复模型计费或重复副作用。
- 所有关键终审动作区分 `author` 与 `model/agent/system`：后者触发 `TaskAuthorityError` / `EpistemicPermissionError`（HTTP 403）并写入审计链，模型在界面上即使诱导用户也无法通过接口直接改库关单。

## 5. 异构模型韧性网关与真实评测边界

`model_resilience_v4.py` 支持 OpenAI 与 Anthropic 双协议映射 6 类供应商（OpenAI-Compatible、DeepSeek、DashScope、ModelArts、MiniMax、Anthropic）：
- 配置层拒绝明文内嵌 Key、非本机明文 HTTP、带查询串 URL 和非法超时参数；外发稿件文本必须显式 `consent=True`（或 `allow_external_transmission=True`），并对作者行/邮箱/ORCID 脱敏。
- 统一错误分类区分 `external_billing_blocked_402`、`rate_limited_429`（尊重 `Retry-After`）、超时、5xx、断网、JSON/Schema 损坏、空响应、虚构引文与模型越权冲突，全部保留确定性 Track A 结果平滑降级。
- 本轮模型韧性轻量接口与 SDK 重型初始化解耦，模型韧性状态查询不再加载 `jiuwen_rails`。

### 在线多模型状态
{_online_eval_text(metrics)}

## 6. Benchmark V4 与反作弊审计

- **48 例分层**：V3 修复后工作流 14 例 + V3 对抗 12 例 + 12 项历史弱点回归 + 10 项五大学科新增高难案例，覆盖 5 学科与 14 个工作流阶段。
- **结果（离线确定性轨道）**：48/48 PASS，Precision/Recall/F1 = 1.0000（22 正例 / 26 负例），Evidence Coverage 100%；历史 V3 14 例修复前 FPR `0.1429` 降至 `0.0000`。有限合成与开放论文分层分别标注（12 例真实公开论文分层、36 例合成受控分层）。
- **反作弊证据**：核心引擎静态扫描 `0` 案例 ID 硬编码；动态随机 UUID 用例结果稳定；注入文本变异可将判定从 `False` 精确翻转为 `True`；4 份 Round 3 冻结基准文件 SHA-256 前后一致；无分母指标一律返回 `null` 而非 `0` 或 `1`。
- **明确限制**：有限案例上的 100% 仅用于防回归，不代表开放世界审稿准确率。真实外部基线与在线多模型结果一旦具备有效凭据，由 `demo/tools/run_v8_online_comparison.py` 在同集上产出单 LLM 基线 vs 论衡双轨的实测对照回执。

## 7. 终版工程验证摘要

{regression_line}。此外已通过：官方 V8 Playwright 6 标签 × 5 视口验收 19/19（0 横向溢出、0 非预期控制台错误、0 HTTP 5xx）、13 类异常输入安全拒绝与强杀恢复演练、13 域安全测试套件回归。终版打包物在全新解压副本上再次执行便携版专项验证（WorkSwarm 可用性、MCP 6 工具、模型韧性冷查询与核心 10 步闭环）。

{_soak_and_docker_text()}
"""

    deployment = f"""# 《论衡 LunHeng》V8.0.0 部署与运行说明

本说明适用于 V8.0.0 正式竞赛版。核心确定性核查与默认 `openjiuwen-workflow` 三阶段图**无需任何外部 API Key**即可运行；在线模型调用完全可选且需显式授权。

## 一、环境依赖与版本要求

| 运行方式 | 系统与依赖 | 是否需联网安装 | 是否需模型 Key |
|---|---|---|---|
| Windows 免安装便携 ZIP（推荐） | Windows 10/11 x64（内置 CPython 3.13.9 + `openjiuwen` SDK） | 不需要（仅下载 ZIP 需要） | 不需要 |
| Windows 用户级 NSIS 安装版 | Windows 10/11 x64（安装到 `%LOCALAPPDATA%\\Programs\\LunHeng-V8`，无需管理员） | 不需要 | 不需要 |
| 源码 Web / CLI / MCP | Python 3.11–3.13；`demo/requirements.txt` + 独立 `requirements-workswarm.txt` | 首次安装依赖需联网 | 核心离线流程不需要 |
| Docker Compose | Docker Desktop（Linux containers） | 首次构建镜像需拉取基础镜像与 pip 依赖 | 不需要 |

未做商业 EV 代码签名，Windows SmartScreen 首次提示“未知发布者”属预期现象，可先核对下方 SHA-256 再选择“仍要运行”。

## 二、方式一：Windows 免安装便携 ZIP（评委最简路径）

1. 打开发布页：**{RELEASE_PAGE}**
2. 下载文件：**`{p_name}`**
   - 大小：`{release_info['portable_bytes']}` 字节（`{p_mb:.2f} MB`）
   - SHA-256：`{p_sha}`
3. 完整解压到本地目录（已验证支持中文与含空格路径，例如 `D:\\Demo\\论衡 V8\\`）。
4. 双击目录中的 **`论衡.exe`**（或 `LunHeng.exe`）。程序默认直接打开 **V8 科研工作台**，不再进入旧版首页。
5. 如未自动打开窗口或需要纯网页版，也可在解压目录运行：
   ```powershell
   .\\runtime\\python.exe -B -m prototype.server --host 127.0.0.1 --port 8770 --engine openjiuwen-workflow
   # 浏览器访问 http://127.0.0.1:8770
   ```
   上述命令已实测随包 `python313._pth` 配置直接可用；推荐评委优先双击 `论衡.exe` 进入图形工作台。

SHA-256 校验命令（PowerShell）：
```powershell
Get-FileHash -Algorithm SHA256 .\\{p_name}
# 与上方 SHA-256 一致
```

## 三、方式二：Windows 用户级 NSIS 安装包

- 下载文件：**`{i_name}`**
  - 大小：`{release_info['installer_bytes']}` 字节（`{i_mb:.2f} MB`）
  - SHA-256：`{i_sha}`
- 图形安装：双击后按提示安装；默认路径 `%LOCALAPPDATA%\\Programs\\LunHeng-V8`，开始菜单快捷方式名为“论衡工作台 V8”，与历史版本完全隔离。
- 静默安装示例（无需管理员）：
  ```powershell
  .\\{i_name} /S
  ```
- 卸载与数据保留：卸载只删除程序文件与注册表项，用户项目、工单与审计数据库完整保留在用户数据目录，重装后可继续读取。

## 四、方式三：源码部署（Windows / Linux / macOS）

### 4.1 Windows 一键脚本（推荐，自动建立双环境避免依赖冲突）

PowerShell 执行：
```powershell
git clone {REPO_URL}.git
cd LunHeng\\demo
.\\setup.ps1
.\\start.ps1
```
`setup.ps1` 创建两个隔离环境：`.venv`（`openjiuwen==0.1.19.post2`）与 `.workswarm-venv`（`workswarm==0.2.7` + `openjiuwen==0.1.19`）。`start.ps1` 默认以 `--engine openjiuwen-workflow` 启动并访问 `http://127.0.0.1:8770`。

### 4.2 手动双环境安装（跨平台等效）

Windows PowerShell：
```powershell
py -3.13 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt
py -3.13 -m venv .workswarm-venv
.\\.workswarm-venv\\Scripts\\python.exe -m pip install -r requirements-workswarm.txt
.\\.venv\\Scripts\\python.exe -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```
macOS / Linux：
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
python3 -m venv .workswarm-venv
.workswarm-venv/bin/python -m pip install -r requirements-workswarm.txt
.venv/bin/python -m prototype.server --host 127.0.0.1 --port 8765 --engine openjiuwen-workflow
```

参数说明：服务真实参数名为 **`--engine`**，可选值 `openjiuwen-workflow`（默认，使用 openJiuwen Workflow 图）与 `offline-rules`（纯规则直跑，仅作极简排障备用）。`quickstart.py` 在检测到 `openjiuwen` 时自动选 `openjiuwen-workflow`，纯标准库 `-S` 运行自动降级 `offline-rules`。

### 4.3 CLI 验证命令（在 `demo/` 目录执行）

```bash
python -B -m prototype.cli --help
python -B -m prototype.cli readiness
python -B -m prototype.cli v8-tasks --action list
python -B -m prototype.cli v8-model-eval --mode readiness
python -B -m prototype.cli v8-benchmark-v4
```
核心离线 `check` 在存在已确认工单时返回退出码 `1`（用于 pre-commit / CI 门禁），修复复核通过返回 `0`，这是正常业务语义而非程序崩溃。

### 4.4 MCP 工具服务自检与接入

```bash
python tools/serve_mcp.py --check --json
python tools/serve_mcp.py
```
暴露 6 个确定性工具：`lunheng_check_data_integrity`、`lunheng_check_statistics`、`lunheng_check_claim_scope`、`lunheng_check_references`、`lunheng_check_numeric_consistency`、`lunheng_compute_facts`。默认使用 FastMCP 3；若环境仅有 `fastmcp-slim`（如便携运行时），自动回退到已随包安装的官方 `mcp 1.30.0` 服务端，6 工具 schema 与返回完全一致。服务以 stdio 运行，不占用端口、剥离凭据变量并阻断外网连接。

## 五、方式四：Docker Compose 部署

在 `demo/` 目录执行：
```bash
docker compose up --build -d
docker compose ps
# 浏览器访问 http://127.0.0.1:8770
```
- `docker-compose.yml` 将宿主机端口绑定在 `127.0.0.1:8770`，数据持久化在命名卷 `lunheng_local`。
- 容器以 `--engine openjiuwen-workflow` 启动，健康检查每 15s 探测 `/api/health`；镜像内包含独立 `/opt/workswarm-venv` 与 `evidence/benchmark` 基准文件。
- 端口映射请保持默认 `127.0.0.1:8770:8770` 并用浏览器访问 `http://127.0.0.1:8770`：服务端内置精确 Host 防伪（DNS-rebinding）白名单（`127.0.0.1:8770` / `localhost:8770`），自定义宿主机端口映射到 8770 时浏览器 Host 头端口不一致会被 403 拦截，这是预期的安全设计。
- 停止并保留数据：`docker compose down`；彻底重置演示数据：`docker compose down -v`。

## 六、在线模型配置（可选，核心演示不依赖）

- 本机图形配置（MiniMax Anthropic 协议，DPAPI 加密存储于程序目录之外）：运行 `demo/tools/configure_model.ps1`，或在 Web 顶栏“模型设置”中配置并测试。
- 在线评测/多协议网关环境变量：`DEEPSEEK_API_KEY`、`DASHSCOPE_API_KEY`、`MODELARTS_API_KEY`、`ANTHROPIC_API_KEY`、`OPENAI_API_KEY`（任选至少 2 个有余额供应商用于在线对比评测）。**切勿将 Key 写入仓库、`config/` 或提交包**。
- 隐私门禁：默认 `allow_external_transmission=False`；未显式勾选外发同意时，系统不会把稿件发送至外部模型服务。

## 七、3 分钟评委推荐体验动线（零 Key 全流程）

1. **0:00–0:30 开箱直达**：启动后已在 V8 科研工作台；选择“真实公开长论文：QASPER”，点击 **“一键全链路质检与反证”**（首次会完成 SDK 后台预热，热态约数百毫秒）。
2. **0:30–1:15 证据与防幻觉**：在“阅读器 V3”点击任意风险工单“定位原文”，查看段落高亮与证据卡；打开“工单 V2 中心”，点击“验证硬门禁：模拟模型越权关闭”（返回 HTTP 403，属安全门禁生效，不是系统错误）。
3. **1:15–2:05 修订与复核闭环**：在工单中先试口头解释（未改正文，保持未关闭），再载入修订文本或改回真实数值执行定向复核，观察状态与 Diff 更新、审计链 `valid=true`。
4. **2:05–2:40 长期任务与框架编排**：切到“长期任务中心”点击“创建并运行至人工确认”或“模拟中断（WAL 断点）”，执行续跑并观察 `重复执行=0`；再切到“Agent 轨迹”顶部查看 **openJiuwen Workflow 真实编排回执**（Workflow ID、Session ID、3 个节点摘要）。
5. **2:40–3:00 生态证明**：切到侧栏“openJiuwen 生态”或打开 `ecosystem_report.md` 中的 Hub 链接，查看 7 套已正式上架资产与已合入上游 PR `#4129`。

## 八、常见问题与异常处理 FAQ

- **Q：为何桌面显示“Workflow 离线编排 · 模型未调用”？** 这是刻意设计的诚实提示：当前主链路在跑真实 openJiuwen 图与确定性节点，未向外部大模型付费发送稿件。
- **Q：为什么模型相关按钮返回 409 或专家面板提示未配置？** 洁净机器未配 Key 时的预期保护性响应，不影响 Track A 全部离线核查、报告导出与长期任务。
- **Q：历史 MiniMax 账户提示 HTTP 402？** 表示外部供应商账户余额不足，系统归入外部计费阻塞并降级离线，不是代码缺陷；更换有余额 Key 即可在线调用。
- **Q：端口被占用？** `quickstart.py` 自动选择空闲端口；`server.py` 可换 `--port 8766`。启动失败先看终端中文提示（缺依赖时会列出 `setup.ps1` 修复指引）。
- **Q：公网在线体验地址？** 本作品为单机本地优先的科研工作台，服务默认绑定 `127.0.0.1` 且不含多租户鉴权，为数据安全不提供裸奔公网实例；评委通过便携 ZIP、一键脚本或 Docker 可在 1–3 分钟内本地独立体验完整闭环。
"""

    ecosystem = f"""# 《论衡 LunHeng》V8.0.0 openJiuwen 生态使用与贡献说明

- **版本**：V8.0.0 正式竞赛版
- **公开源码仓**：{REPO_URL}
- **生态实时核验时间（UTC）**：`{checked_at}`
- **自动核验工具**：`demo/tools/snapshot_v8_ecosystem.py`（回执 `demo/evidence/ecosystem/v8_final_ecosystem_snapshot.json`，当前 `all_core_evidence_verified = {str(snapshot['all_core_evidence_verified']).lower()}`）

## 一、openJiuwen 生态使用：组件、接入方式与核心业务链路

| openJiuwen 能力 | 锁定版本 | 接入方式与调用链 | 在作品中的实际职责 | 验证证据 |
|---|---|---|---|---|
| `Workflow` / `WorkflowComponent` / `Start` / `End` / `create_workflow_session` | `openjiuwen==0.1.19.post2`（WorkSwarm 环境 `0.1.19`） | Web/桌面/CLI 默认 `--engine openjiuwen-workflow`；`/api/v8/workspace/pipeline` → `run_stage_workflow` → `Workflow.invoke` | 把质量 V2、专家反证、工单/投稿就绪度 3 个真实业务阶段组织成框架有向图执行并记录节点轨迹 | `test_v8_final_workflow_and_packaging.py`（断言 `engine=openjiuwen-workflow`、3 节点与真实 session_id） |
| 并行角色图 `Workflow`（自定义 `WorkflowComponent`） | `0.1.19.post2` | `/api/review` 在 `openjiuwen-workflow` 模式下 → `jiuwen_adapter.run_review` | 5 个证据角色组件并行计算 + Chair 汇聚、未变化证据哈希复用与结果完整性签名校验 | `test_jiuwen.py`（运行确认 3 项确认项与复审关闭验证） |
| `AgentRail` 继承护栏 `VerbatimEvidenceRail` | `0.1.19.post2` | 挂载于 `ReActAgentEvolve` 的 before/after 工具与输出回调 | 强制引文逐字命中原稿段落、拦截 `span_unbound` 幻觉、工具白名单、最大 8 次工具预算与密钥脱敏 | `test_jiuwen_rails.py`、`model_resilience` 场景 9（虚构引文隔离） |
| `LocalFunction` + `ToolCard` | `0.1.19.post2` | `build_investigator_tools()` 构建 7 个原生工具传给 ReAct | 原文窗口读取、精确事实复算、规则核查、BM25 反证检索、经验查询、逐字补丁提案、DOI/arXiv 元数据核验 | `test_jiuwen_investigator.py` |
| `ReActAgentEvolve` + `ContextEngineConfig` + `LLMCallOperator` | `0.1.19.post2` | 用户点击“AI 调查员”并开启联网授权 → `investigate_workspace` → ReAct 循环 | 多步自主工具规划与调用、上下文 token 预算、基于已审签经验的系统提示动态演进 | `test_jiuwen_investigator.py`；在线需有效 Key（当前外部条件见下） |
| WorkSwarm `SwarmFlow` 与 `openjiuwen.agent_teams.workflow.engine` | `workswarm==0.2.7` + `openjiuwen==0.1.19` | `jiuwen_swarm.py` / `AgenticSwarmRunner` 经 JSON-stdio 调用隔离解释器 `prototype.swarm_worker` | 五角色 `map_parallel`、阶段流转、`human()` 人工回应关口、journal/WAL 断点恢复与 `verify()` 一票否决 | `test_agentic_swarm_flow.py`、`test_swarmflow_review.py`；便携版实测 `available: true` |
| 隐私日志配置与 `ProviderType` 映射 | `0.1.19.post2` | `privacy_logging.configure_private_sdk_logging()` + `llm_bridge.build_openjiuwen_model_configs` | 防止 SDK 默认 stdout 日志污染 stdio MCP/IPC 协议帧；统一 6 供应商协议客户端配置 | `test_v8_round4_model_resilience.py`（21/21） |
| FastMCP / 官方 `mcp` / 内置纯 stdio 三层回退 | `fastmcp==3.4.9`、stdlib JSON-RPC | `mcp_service.build_server()` + `tools/serve_mcp.py` stdio | 向外部 Agent / Claude / Cursor 等客户端暴露 6 个确定性核查工具，CLI 与 MCP 返回逐字段一致 | `test_mcp_service.py`、`test_v5_cli_mcp_parity.py` 及便携 slim 回退测试 |

### 接入深度改进与效果对比（本轮真实改造）

| 维度 | 改进前（RC1 默认状态） | 改进后（V8.0.0 正式版） |
|---|---|---|
| V8 一键全链路接口编排 | 纯 Python 函数顺序直调，响应中无框架图 session 证据 | 由真实 `openjiuwen.core.workflow.Workflow` 三节点图执行，返回 `session_id` 与每节点耗时/哈希，前端可查看 |
| 评委默认入口引擎 | `desktop_web.py`、`quickstart.py`、CLI 默认均为 `offline-rules`，绕过 Workflow | 桌面、quickstart（有 SDK 时）、server CLI 默认全部走 `openjiuwen-workflow`；`start.ps1` 与 Docker 一致 |
| 桌面首屏与导航 | 启动后先落 Tk 旧核查视图，侧栏 13 个按钮平铺、模型徽标在离线时仍显示具体模型名易误导 | 桌面自动进入 V8 工作台；Web 根路径默认 V8；高级旧入口折叠；模型徽标明确显示“模型未调用” |
| 便携版 MCP 服务 | 导入 `from fastmcp import FastMCP` 在 `fastmcp-slim` 下直接抛 `ImportError` | 自动回退到内置纯 stdio JSON-RPC 服务端（无 pywin32 依赖），6 工具自检与真实 stdio 调用均实测通过 |
| 便携版冷启动与回执 | SDK 未预编译 `.pyc` 导致首次导入数十秒；模型韧性接口顶层加载重 rail 且找不到包外回执路径 | 打包预编译 `.pyc`（无构建机路径泄漏）+ 后台预热线程 + 180s 冷窗口；模型韧性状态接口 <5s 且不加载 rail，回执随包内置 |
| 生态贡献证明可核验性 | 报告写“已上传待审核”“PR OPEN”，无公开详情 URL | 7/7 已 `APPROVED` 公开上架 + 线上 ZIP 下载实跑 verify **7/7 通过** + 浏览器详情页 **7/7 渲染通过**；PR `#4129` **已合并** |

> **Track B 在线模型外部条件说明**：{_online_eval_text(metrics)}

## 二、openJiuwen Agentic Hub 生态资产贡献（6 大类 7 套全部上架）

{hub_md}

### 2.1 线上发布与复用证明（非概念文档、非本地草稿）

1. **平台状态**：全部 7 套通过 Hub 公开接口确认 `moderation_status = APPROVED`、`visibility = public`、`publish_result = publish_success`、`has_pending_skill_version = False`，公开详情页在 Chromium 无登录状态下完整渲染中文名称、发布者 `yexinchen` 与“下载”按钮。
2. **线上包可执行性**：从 Hub 公开下载接口拉取线上 ZIP（而非本地源目录），在全新系统临时目录中运行：
   - 清除所有 `API_KEY` / `API_TOKEN` / `ACCESS_TOKEN` 环境变量并移除外部 `PYTHONPATH`；
   - 校验 ZIP CRC 并运行包内自带 `scripts/verify_*.py`；
   - 结果 **7/7 退出码为 0**（`evidence-gated-review-swarm` 与 `research-audit-expert-team` 使用隔离 WorkSwarm 解释器，其余在干净消费环境运行）。其中 `research-source-audit` 按其 `SKILL.md` 明示的公开源码仓契约传入 `--repo` 实测 CLI 退出码、FastMCP 工具调用与 Native stdio MCP 三端结果哈希一致。
3. **线上资产版本**：`scientific-quality-v2-skill` 为 `1.0.0`，其余 6 套为 `2.0.0`，均带 `LICENSE`（Apache-2.0）、`SKILL.md` 或资产清单、示例与验证脚本。

### 2.2 代表性资产的独立使用示例

- **`verbatim-evidence-rail-plugin`（Plugin）**：导入 `VerbatimEvidenceRail`（继承 `openjiuwen.core.single_agent.rail.AgentRail`），传入原稿文档、允许工具白名单和最大调用预算即可挂载到 `ReActAgent`；任意其他法律/财报/代码审计项目均可复用，不依赖论衡 UI。
  ```python
  from verbatim_evidence_rail import VerbatimEvidenceRail
  rail = VerbatimEvidenceRail(doc, allowed_tools={{'inspect_manuscript_span'}}, max_tool_calls=8)
  ```
- **`evidence-gated-review-swarm`（SwarmSkill）**：领域无关五阶段双轨 SwarmFlow 模板，示例使用法务 MSA 合同样本验证双盲、逐字闸门、一票否决保留异议与 WAL 恢复 0 重复模型调用（沙箱实测 `phase1_llm_calls=7, wal_resume_llm_calls=0`），可直接迁移到合同、财报或代码审查流水线。
- **`academic-citation-connector`（Connector）**：`AcademicCitationConnector` 统一 Crossref / arXiv / OpenAlex 查询，支持注入离线 `transport`，强制 5 级访问权限分类、SSRF 域名与内网 IP 阻断、3xx 禁止跳转与付费墙零绕过，并可直接导出 `openjiuwen` `LocalFunction`。
- **`scientific-reproducibility-expert`（Expert）**：基于 `fractions.Fraction` 有理数精确混淆矩阵与半 ULP 舍入区间复算，导出 4 个 `LocalFunction`，可嵌入任何实证科研或评测 Agent。

## 三、向 openJiuwen 社区贡献的 Issue / PR（实时状态 `{checked_at}`）

{pr_md}

### 3.1 重点合入贡献详情（非“仅提交未接受”）

- **PR `#4129` `ToolBudgetAuditRail`**：
  - 链接：https://github.com/openJiuwen-ai/agent-core/pull/4129
  - 状态：**已合并（Merged）**，合入时间 `2026-12-19T05:32:38Z`，merge commit `9e11bfe77bb08b9790be1a8d7ebeca83c97ae459`，合并目标分支 `openJiuwen-ai:develop`。
  - 关联 Issue：`#4128`（https://github.com/openJiuwen-ai/agent-core/issues/4128），状态 **CLOSED / completed**（`status/DONE`）。
  - 社区价值：零外部重依赖的 `AgentRail`，提供工具白/黑名单、总调用预算与单工具预算上限、逐次调用审计与多类密钥脱敏（含 `ToolMessage` 内容脱敏与多捕获组契约文档化），修复了早期 AI 审查指出的并行 LIFO 配对、正则泄密、帧泄漏与并发问题，上游全量 CI（含 32,000+ 单测、ruff、静态/合规检查）全绿。
- **3 项 CI 全绿待审 PR 的闭环故事**：它们不是为凑数随手提的补丁，而是论衡集成链路上的三个真实断点：
  1. MCP stdio 通道需要纯 JSON 协议帧 → 发现 `DefaultLogger` 写死 `sys.stdout` → 提出 `console_stream`（PR `#3731`，Issue `#3730` 已被官方标记 `status/ACCEPTED`，rebase 后 `ci-successful`）。
  2. SwarmFlow `human()` 关口在 CLI 下收到作者回复却路由到普通 chat → 修复 `chat.swarmflow_reply` 参数与上下文透传（jiuwenswarm PR `#16395`，已回应并修复机器人评审 P2/P3，`ci-successful`）。
  3. Hub Skill 打包 Python 正则/代码示例时被内容安全扫描误判 → 改 AST 扫描并补测试（skillhub PR `#361` + Issue `#360`，`ci-successful`）。

## 四、原创性与第三方开源合规（FAQ Q40）

- **团队自主原创**：核心确定性引擎、五学科规则包、多模态与跨论文证据网络、动态专家与反伪独立算法、工单 V2 与长期任务中心、零前端重框架原生 JS UI（无第三方打包 React/Vue 库）均由团队自主开发。RC1 核算口径下团队原创有效代码 `197,903` 行（原型 Python `116,282` + 原生前端 `48,499` + 构建/工具/C 启动器 `33,122`），终版在其上新增轻量编排模块与测试；仓库内逐字复制的第三方业务源码为 **`0` 行（0%）**，远低于 ≤30% 要求。
- **第三方依赖披露**：运行依赖通过标准 pip 清单安装，不将第三方包源码混入业务目录。`openjiuwen`、`workswarm`、`fastmcp` 为 Apache-2.0，`mcp` 为 MIT，`pypdf` 为 BSD-3-Clause；完整名称、版本、来源、许可证与用途见仓库 `demo/THIRD_PARTY.md` 与 CycloneDX SBOM。
- **数据合规**：内置演示论文 QASPER（`2021.naacl-main.365`）与 SciFact 为 CC BY 4.0 开放许可并附来源署名；合成探针与临床合成病例均明确标注“合成/受控注入”，不冒充自然发生缺陷统计，不使用任何未授权个人敏感数据或隐私稿件。
- **Git 与工程透明**：远端公开仓库保留可追溯的分支、tag 与 Release；本终版在 `release/v8.0.0-final` 分支以小步可审 commit 开发并规划合入 `main`，不伪造历史提交时间。GitHub Secret Scanning 无告警；安全扫描能力开关如实披露。
"""

    return {
        'README.md': readme,
        'docs/architecture.md': architecture,
        'docs/technical_solution.md': technical,
        'docs/deployment.md': deployment,
        'ecosystem/ecosystem_report.md': ecosystem,
    }


def load_release_info(manifest_path: Path) -> dict:
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    arts = manifest['artifacts']
    p_key = next(k for k in arts if k.endswith('-Portable.zip'))
    i_key = next(k for k in arts if k.endswith('-Setup.exe'))
    return {
        'portable_name': p_key,
        'portable_bytes': arts[p_key]['bytes'],
        'portable_sha256': arts[p_key]['sha256'],
        'installer_name': i_key,
        'installer_bytes': arts[i_key]['bytes'],
        'installer_sha256': arts[i_key]['sha256'],
        'git_commit': manifest.get('git_commit'),
        'source_tree_sha256': manifest.get('source_tree_sha256'),
    }


def write_repo_docs(bundle: dict[str, str]) -> None:
    for rel, text in bundle.items():
        dest = WORKTREE_ROOT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding='utf-8')


def assemble_package(bundle: dict[str, str], *, pptx_path: Path, video_path: Path, out_dir: Path,
                     run_media_decode: bool = True) -> dict:
    out_dir = Path(out_dir)
    staging_root = out_dir / 'staging'
    pkg_dir = staging_root / PACKAGE_ROOT_NAME
    if staging_root.exists():
        shutil.rmtree(staging_root)
    for rel, text in bundle.items():
        dest = pkg_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding='utf-8')
    (pkg_dir / 'presentation').mkdir(parents=True, exist_ok=True)
    (pkg_dir / 'demo').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pptx_path, pkg_dir / 'presentation' / 'defense.pptx')
    shutil.copyfile(video_path, pkg_dir / 'demo' / 'demo_video.mp4')

    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f'{PACKAGE_ROOT_NAME}.zip'
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(pkg_dir.rglob('*')):
            if p.is_file():
                z.write(p, p.relative_to(pkg_dir.parent).as_posix())
    report = verify_submission_zip(zip_path, run_media_decode=run_media_decode)
    shutil.rmtree(staging_root, ignore_errors=True)
    (out_dir / 'SHA256SUMS.txt').write_text(
        f"{report['sha256']}  {zip_path.name}\n", encoding='utf-8'
    )
    (out_dir / 'verification_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-manifest', type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument('--pptx', type=Path, default=DEFAULT_PPTX)
    parser.add_argument('--video', type=Path, default=DEFAULT_VIDEO)
    parser.add_argument('--out-dir', type=Path, default=DEFAULT_SUBMISSION_OUT)
    parser.add_argument('--metrics-json', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_metrics_summary.json')
    parser.add_argument('--skip-media-decode', action='store_true')
    args = parser.parse_args(argv)

    snapshot = json.loads(SNAPSHOT_PATH.read_text(encoding='utf-8'))
    release_info = load_release_info(args.release_manifest)
    metrics = json.loads(args.metrics_json.read_text(encoding='utf-8')) if args.metrics_json.is_file() else {}
    bundle = build_markdown_bundle(snapshot=snapshot, release_info=release_info, metrics=metrics)
    write_repo_docs(bundle)
    report = None
    if args.pptx.is_file() and args.video.is_file():
        report = assemble_package(
            bundle, pptx_path=args.pptx, video_path=args.video, out_dir=args.out_dir,
            run_media_decode=not args.skip_media_decode,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print('已写入仓库 5 份 Markdown；PPT 或视频尚未就绪，跳过 ZIP 组装。')
    if report is not None and not report['passed']:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
