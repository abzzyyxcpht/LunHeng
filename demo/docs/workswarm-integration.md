# WorkSwarm 实际集成与可复现边界

本版使用 WorkSwarm 安装环境中的真实 SwarmFlow 引擎执行流程。流程是“五项并行规则核验 → 作者补证 → 定向复核 → 结果交付”。原有同步脚本和手工伪造 `agent_completed` 的执行器已移除。

## 已实现与未实现

| 项目 | 本版状态 |
| --- | --- |
| `run_workflow` 加载 `META` 与 `async def run(args)` | 实际执行，严格语法与确定性检查 |
| `map_parallel` | 引擎创建并行分支与汇合；分支调用已有确定性核验工具 |
| `phase`、`log` | 引擎原生进度事件；工具完成以日志描述，不冒充模型角色 |
| `human` | 自定义 `AgentBackend` 的人工会话实现；无模型回退 |
| 作者等待与恢复 | 真实 `WorkflowAborted(reason='pause')`、原生日志/WAL与稳定关联号 |
| 作者回应、修改后的复核 | 原审计历史保留；只重算受材料变化影响的规则 |
| WorkSwarm Web 服务与 Leader 团队会话 | 未部署，不宣称完成服务端联调 |
| 六名模型专家或交叉辩论 | 未实现；实际是五项确定性工具，无模型调用 |
| 突然断电后的任意执行点恢复 | 不承诺；已完成作者等待关口可重启恢复，日志异常明确拒绝 |

初始规则输出继续使用 `offline-rules` 模式，保持原有审计包校验。编排的运行编号、状态、原生事件及实际依赖版本保存在外层工作流记录，避免改写已签入内部一致性链的审计字段。哈希用于本地一致性检查，不是外部签名或可信存证。

## 环境隔离

本机验证环境的发行版元数据为 `workswarm==0.2.7`、`openjiuwen==0.1.19`。应用自己的 Core 环境与 WorkSwarm 环境分别安装，不能将两个 Core 版本混装。

独立解释器按以下顺序寻找：

1. 管理员配置的 `LUNHENG_WORKSWARM_PYTHON`。
2. `demo/.workswarm-venv/Scripts/python.exe`（Linux 为 `bin/python`）。
3. 开发工作区父目录现有 `_wsenv/Scripts/python.exe`。

如需另行安装，先创建独立虚拟环境，再安装 `workswarm==0.2.7`，保留其官方声明的 `openjiuwen==0.1.19` 依赖。首次安装需要联网，依赖包不包含在提交 ZIP 中。安装完成后必须用运行时探针与集成测试确认，包版本号本身不能证明接口可用。

```powershell
# 在 demo 目录执行；不会读取模型密钥。
.\.venv\Scripts\python.exe -c "from prototype.jiuwen_swarm import runtime_status; print(runtime_status())"
.\.venv\Scripts\python.exe -m unittest prototype.tests.test_swarmflow_review prototype.tests.test_swarmflow_runtime -v
```

探针会真正导入 `openjiuwen.agent_teams.workflow.engine.runner.run_workflow`，并返回两个发行版版本、Python 版本及能力边界。探针失败时返回 `available=false`，不得降级为假的成功流程。

## 应用与工作流的接口

`prototype/jiuwen_swarm.py` 只依赖标准库，经隐藏子进程和标准输入/输出 JSON 与 `prototype/swarm_worker.py` 通信。应用进程不导入 WorkSwarm 版本的 Core。

```python
runner = WorkSwarmRunner(storage_root=server_owned_storage)
first = runner.start(document, provenance=provenance)
restored = runner.get(first['run_id'])
last = runner.resume(
    first['run_id'], first['pending']['correlation_id'], '作者说明',
    document=revised_document, provenance=revised_provenance,
)
```

`start` 返回 `awaiting_author` 或 `completed`；`resume` 返回复核后的 `completed`。结果含 `review`、`history`、`provenance`、`pending`、`events`、`runtime`。无新增材料时，说明仅被记录，不自动关闭问题。没有未闭合问题的运行直接交付结果。

存储目录由服务器指定，HTTP 请求不能指定任意路径或解释器。运行编号为 `lh_` 加 32 位十六进制随机值。恢复时验证轮次、材料和审计历史；并发重复回应由文件锁串行化，已完成的运行拒绝再次回应。

## 原生事件的来源

外层事件明确记录来源：

- `openjiuwen-engine`：引擎直接产生的工作流开始、阶段、日志、human 节点开始/完成和流程完成事件。
- `lunheng-human-backend`：本地人工接口实际请求或接收作者回应；实现 SDK 规定的后端事件责任。
- `lunheng-host`：引擎已抛出真实暂停信号并写入原生 pause WAL 后，由宿主生成的界面暂停状态。

SDK 对 `human` 节点也使用 `agent_started/agent_completed` 事件名。节点类型以原生 `node_type='human'` 为准，不能因此宣传成模型 Agent。实际五项规则输出对应 `tool_completed` 日志。

## 数据、调用与故障

该工作流不需要模型密钥。子进程环境移除常见 API 凭据，网络守卫禁止外部连接，仅保留 Windows asyncio 自身所需的回环通信。模型后台调用入口明确拒绝执行；报告 `model_calls=0`。这不影响应用另行授权的语义审查功能。

原始稿件、作者回应与运行日志都保存到本机 `.local/workswarm`，不应进入公开提交包。子进程诊断输出不会原样返回浏览器。模型功能、编排功能与历史审计包互相独立，不能把规则执行结果解释为模型审稿质量。

## 验证内容

集成测试使用实际已安装引擎和独立子进程，覆盖作者等待、退出后重启恢复、只解释不关闭问题、仅匹配规则随修订关闭、错轮次、重复回应、无效材料及本地记录损坏。测试发现缺失 WorkSwarm 环境时会明确跳过；发布验收必须提供真实环境中通过的记录，不能把跳过当通过。

应用发布时应同时保留这些可复现源码和测试，删除测试临时目录、日志与虚拟环境副本；已提交 V5 及本地作者运行记录应按其用途单独保留。
