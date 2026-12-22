# 《论衡 LunHeng》V8.0.0 系统架构设计

## 1. 设计原则与当前版本（V8.0.0）

1. **确定性事实与模型推断严格分层**：事实计算不依赖概率模型；模型与专家意见是候选，不能覆盖确定性冲突或关闭工单。
2. **生态框架进入默认主链路而非外挂展示**：评委默认路径（Web 首页 `/`、桌面 EXE、`quickstart.py`、源码服务与 Docker）均以 `openjiuwen-workflow` 为默认引擎；V8 一键全链路分析通过真实 `Workflow.invoke` 执行三阶段有向图。
3. **零密钥可用、在线能力真实**：未配置有效 API Key 时，Track A 图节点与 WorkSwarm 规则/人工关口完全离线运行（0 Token、0 伪造调用）；配置并显式授权后，Track B 真实调用在线模型并记录来源与用量。
4. **程序目录只读、数据按项目隔离**：便携版与安装版所有 SQLite WAL 数据库均写入用户数据目录（`--db-path` 或 `%LOCALAPPDATA%` 下目录），绝不写入程序目录。

## 2. 总体架构图

```mermaid
flowchart TB
    subgraph Client["交互层（默认直达 V8 科研工作台）"]
        WEB["Web 研究工作台 /（默认 workspace-v3）\n6 标签无闪烁外壳 + 折叠式高级工具"]
        DESK["Windows 原生桌面 EXE / NSIS\n自动进入 V8 研究工作室（WebView2）"]
        CLI["CLI 与 Quickstart\n默认 openjiuwen-workflow"]
        MCP["MCP 工具服务（stdio）\nFastMCP 3 / 官方 mcp 自动兼容"]
    end

    subgraph API["接口与安全门禁层（默认 127.0.0.1 回环）"]
        SRV["server.py ThreadingHTTPServer\nHost/Origin 校验 · 请求大小上限 · HTTP 403 权限门禁"]
        BR["v8_api_bridge.py / v8_workflow 编排入口"]
    end

    subgraph OJ["openJiuwen 真实执行主干"]
        WFV["openjiuwen_stage_workflow.py\nStart → quality_v2 → expert_collaboration → ticket_readiness → End"]
        WFR["jiuwen_adapter.py\n5 个 EvidenceRoleComponent + EvidenceChairComponent（并行汇聚图）"]
        RAIL["VerbatimEvidenceRail(AgentRail)\n逐字引文绑定 · 白名单 · 预算 · 脱敏"]
        REACT["ReActAgentEvolve + LocalFunction×7\nContextEngineConfig + LLMCallOperator（在线需显式授权）"]
        SWARM["WorkSwarm / SwarmFlow 隔离子进程\nmap_parallel · phase · human · verify 一票否决 · journal/WAL"]
    end

    subgraph Core["自主原创领域引擎（Track A 确定性事实内核）"]
        Q2["scientific_quality_v2\n5 学科规则包 · A/B/C 统计分级"]
        EXP["expert_collaboration_v2\nKahn DAG 专家路由 · 7 信号反伪独立 · 非多数决"]
        TICK["ticket_workflow_v2（11 态）\n口头回复拦截 · 模型越权 403"]
        LONG["long_task_center_v4（9 态）\n步骤级 WAL 检查点 · 0 重复恢复"]
        MM["多模态图表 V2 / 跨论文证据网络 V2\n5 级数值溯源 · 5 级访问权限"]
    end

    subgraph Data["持久化与安全凭据"]
        DB[("用户数据目录 SQLite WAL 集群\nUPDATE/DELETE 防篡改触发器 + SHA-256 哈希链")]
        KEY["Windows DPAPI 凭据存储\n与环境变量密钥隔离"]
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
- Windows V8 便携版体积受控，主运行时预置独立 SwarmFlow `0.1.19` 引擎并在 `portable-runtime.json` 声明引擎来源；子进程通过 `runtime/python313._pth`（含 `studio-sdk` 与 `..\source`）与 180s 冷启动超时窗口执行，启动后后台预热线程提前完成首次导入。

## 5. 状态机与持久化可靠性

- **11 态工单 V2**：初始 `Awaiting Author`，支持定向复核、未解决、已解决、有证据驳回等状态；`actor='model'` 请求终态直接抛权限异常并映射 HTTP 403；仅文本说明无正文 Diff 或复核未通过时不关闭。
- **9 态长期任务**：`pending / planning / running / awaiting_human / paused / recoverable / completed / failed / cancelled`，迁移矩阵校验非法跃迁返回 HTTP 400；每步 `UNIQUE(task_id, step_id)` 检查点使强杀重启后只执行未完成步骤。
- **审计完整性**：SQLite `BEFORE UPDATE / BEFORE DELETE` 触发器拒绝篡改审计表，每条记录链接前序哈希；跨项目访问按 `project_id` 过滤，越权访问返回 403/404。

## 6. 部署拓扑与安全边界

服务默认只监听 `127.0.0.1`，无公网多租户认证与 TLS 终结，不直接裸露公网。MCP 服务端在 `stdio` 模式下剥离凭据环境变量并安装外网 socket 拦截（仅放行 asyncio 本机回环 IPC）。Windows 发行物使用用户级 NSIS（HKCU，无需管理员权限），程序目录与用户数据库目录物理隔离。
