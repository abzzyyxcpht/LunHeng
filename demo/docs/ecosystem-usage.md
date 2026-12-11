# openJiuwen 生态使用清单（论衡 LunHeng）

> **本清单只声明在本仓库中实际运行过的部分。** 每一行的「状态」都对应本机一次真实执行或一次真实导入探针的结果；凡是本作品没有调用过的能力，一律如实标注为「未接入」，不做「计划接入」「可平滑迁移」之类的表述。提交材料中任何关于生态使用的描述，若与本表不一致，以本表为准。

- 队伍：不爱吃冻梨　作品：论衡 LunHeng
- 核查环境：Windows / Python 3.13.9 / 应用环境 `demo/.venv` / WorkSwarm 框架环境 `<仓库根>/_wsenv`
- 本表所有「已实测」结论都有可复现命令，见文末「评委可复现路径」。

## 0. 状态定义与判定口径

开发工作区与 11 月 7 日提交包使用同一组本机编排组件。提交包的确定性核查有四类角色，当前源码增加了数值一致性检查，按五类角色并行执行。下文的随包证据对应归档版本。本版的逐项数值底稿在本机按材料重算，再与本次审查记录的摘要比对；按段模型摘录由配置的模型服务执行。WorkSwarm 已验证到本机 SDK 的启动、暂停和恢复，云平台部署仍待联调。

| 状态 | 判定条件 |
| --- | --- |
| **已实测并随包复现** | 接入代码、集成测试与证据文件都在提交包内；该能力**不需要任何凭据、不调用任何外部服务**。复现只需按包内 `requirements.txt` / `requirements-workswarm.txt` 装一次 Python 依赖（一次联网安装，之后全程离线）。 |
| **已实测但需联网或额外凭据** | 已经真实跑过并留下机器可读证据，但复现这一步**还需要联网（安装依赖或调用外部服务）或需要本机凭据**。 |
| **未接入** | 本作品没有调用它。本表给出「为什么没接」的真实原因，不做能力描述式宣传。 |

补充两点判定口径，避免误读：

1. 「已实测」一律指**本机真的执行过**，不是文档声明、不是版本号推断、不是 `pip show` 能看到的目录。
2. 「已实测但需联网或额外凭据」的项目，本仓库同时提供**离线替代证据**（例如真实模型的原始输出留档），评委不必联网即可看到它确实跑过。

## 1. 总表

| 层级 | 具体组件 | 版本 | 实际用途 | 状态 | 证据文件路径 |
| --- | --- | --- | --- | --- | --- |
| 框架 / 编排 | `openjiuwen` Core（应用环境） | 0.1.19.post2 | 图编排基座：`openjiuwen.core.workflow` 的 `Workflow / WorkflowCard / WorkflowComponent / Start / End / create_workflow_session`，用于「五角色规则核验 → 主席合并」确定性审稿图、语义审查图、范围外反证检索与裁决图；`openjiuwen.core.common.logging.log_config` 关闭 SDK 载荷日志以免稿件内容落盘 | 已实测并随包复现 | `demo/prototype/jiuwen_adapter.py`、`demo/prototype/jiuwen_semantic.py`、`demo/prototype/jiuwen_counterevidence.py`、`demo/prototype/privacy_logging.py`、`demo/prototype/tests/test_jiuwen.py`、`demo/prototype/tests/test_privacy.py` |
| 框架 / 编排 | `openjiuwen` Core（WorkSwarm 框架环境） | 0.1.19 | 独立解释器中的 SwarmFlow 运行时基座：`openjiuwen.agent_teams.workflow.engine` 的 `run_workflow`、journal/WAL、进度事件与 `AgentBackend` 扩展点 | 已实测但需联网或额外凭据 | `demo/evidence/workswarm_runtime_validation.json`、`demo/prototype/swarm_worker.py`、`demo/docs/workswarm-integration.md` |
| 框架 / 编排 | `workswarm`（WorkSwarm 发行版） | 0.2.7 | 提供 SwarmFlow 引擎与平台侧包；本作品只用其编排内核，未部署其 Web 服务 | 已实测但需联网或额外凭据 | `demo/evidence/environment_validation.json`、`demo/evidence/workswarm_runtime_validation.json`、`demo/docs/workswarm-integration.md` |
| 框架 / 编排 | SwarmFlow 算子 `map_parallel` / `phase` / `log` / `human` / journal+WAL | 随 `workswarm 0.2.7` / `openjiuwen 0.1.19` | 真实算子，不是自造实现：`map_parallel` 并行跑五项确定性核验；`phase` 发原生阶段事件；`log` 记录 `tool_completed` 工具完成；`human` 实现「作者补证」人工关口；journal + WAL 提供可重启恢复的原生日志与暂停记录 | 已实测但需联网或额外凭据 | `demo/prototype/swarmflow/lunheng_review_flow.py`、`demo/prototype/swarm_worker.py`、`demo/prototype/tests/test_swarmflow_runtime.py`、`demo/evidence/workswarm_runtime_validation.json` |
| 框架 / 编排 | `openjiuwen.core.workflow` 图编排 | 0.1.19.post2 | 三张真实 SDK 工作流图（证据审计图 4+1 节点、语义审查图 facts→semantic→necessity、反证检索→裁决图），节点内跑确定性检查或已授权的模型调用 | 已实测并随包复现 | `demo/prototype/jiuwen_adapter.py`、`demo/prototype/jiuwen_semantic.py`、`demo/prototype/jiuwen_counterevidence.py`、`demo/prototype/tests/test_jiuwen.py` |
| 框架 / 编排 | `openjiuwen.core.multi_agent`（Agent 团队会话 API） | 0.1.19.post2 | **未接入。** 本机导入探针成功（`create_agent_team_session(session_id, envs, team_id, source_metadata_enabled, kv_cache_runtime)` 可用），但本作品的团队运行时实际来自 WorkSwarm 的 `openjiuwen.agent_teams.workflow.engine`，未调用 `core.multi_agent` 的团队会话 API | 未接入 | `demo/docs/ecosystem-usage.md`（本节 §2.3 记录了导入探针结论） |
| 框架 / 编排 | `openjiuwen.core.memory`（长期记忆） | 0.1.19.post2 | **未接入。** 本机导入探针成功，但 `LongTermMemory` 需要 `register_store(kv_store, vector_store?, db_store?, embedding_model?, message_store?)` 与 `MemoryScopeConfig{model_cfg, model_client_cfg, embedding_cfg}`，即必须再配一个 LLM 抽取服务、一个嵌入服务与持久化存储；本作品没有这些依赖，也没有把它接进任何链路 | 未接入 | `demo/docs/ecosystem-usage.md`（本节 §2.2 记录了导入探针结论） |
| 框架 / 编排 | `openjiuwen.core.retrieval`（知识库检索） | 0.1.19.post2 | **未接入。** 本机导入探针直接失败：`openjiuwen.core.retrieval` 的懒加载在导入期即要求 `chromadb`，而 `demo/.venv` 未安装该包（`importlib.util.find_spec('chromadb') is None`），报错 `ModuleNotFoundError: No module named 'chromadb'`。本作品因此自建 BM25 检索（`prototype/counterevidence.py`，`tokenize` + 滑窗 + 交集排序），未调用 SDK 检索 | 未接入 | `demo/prototype/counterevidence.py`、`demo/evidence/v5_history/counterevidence_public_model.json`（`retrieval.method = "BM25"`） |
| 框架 / 编排 | MCP 工具服务（Model Context Protocol） | `fastmcp 3.4.9` + `mcp 1.30.0` | 新增 `demo/prototype/mcp_service.py` + `demo/tools/serve_mcp.py`：把五项确定性核验与事实计算暴露为 6 个 MCP 工具（`lunheng_check_data_integrity` / `lunheng_check_statistics` / `lunheng_check_claim_scope` / `lunheng_check_references` / `lunheng_check_numeric_consistency` / `lunheng_compute_facts`），stdio 传输，结构化 JSON 返回；MCP 客户端实测结果与直接调用 `engine.audit_role` / `compute_facts` **逐字段相等**；服务进程禁用外网连接、丢弃凭据类环境变量 | 已实测并随包复现 | `demo/prototype/mcp_service.py`、`demo/tools/serve_mcp.py`、`demo/prototype/tests/test_mcp_service.py` |
| 框架 / 编排 | DeepSearch | — | **未接入。** 本机两个环境均未安装 DeepSearch 包或 CLI，本作品也没有任何代码路径调用它；范围外反证使用的是自建本地 BM25 检索，不是 DeepSearch | 未接入 | `demo/prototype/counterevidence.py` |
| 框架 / 编排 | Agent Studio | — | **未接入。** 本作品没有部署或调用 Agent Studio（也没有部署 WorkSwarm Web 服务）；演示形态是本地 Web 应用 + 本地命令行 | 未接入 | `demo/docs/workswarm-integration.md`（明确列出「WorkSwarm Web 服务与 Leader 团队会话：未部署」） |
| 模型 | MiniMax-M3.1-Flash-Preview（Anthropic 兼容协议） | 官方 `anthropic` SDK 1.15.0；端点 `https://api.minimaxi.com/anthropic` | 语义审查、范围外反证裁决、必要性复核的真实模型调用；单轮、无重试、不保留推理内容；模型标识与 token 用量写入证据 | 已实测但需联网或额外凭据 | `demo/prototype/model_adapter.py`、`demo/config/model.json`、`demo/evidence/v5_history/counterevidence_attempts/live_20261019T115419_068756Z/manifest.json`（`provider_calls: 10`）、`demo/evidence/v5_history/counterevidence_public_v2_model.json`（`model: MiniMax-M3.1-Flash-Preview`） |
| 模型 | 官方 Pangu / Qwen / DeepSeek | — | **未接入。** 本作品的模型适配器只支持 MiniMax 的 Anthropic 兼容协议（`prototype/model_adapter.py` 的 `_configuration` 会拒绝其它 provider），未接入任何官方盘古/通义/DeepSeek 官方模型 | 未接入 | `demo/prototype/model_adapter.py` |

> MCP 工具服务所需的 `fastmcp==3.4.9` 与 `mcp==1.30.0` 已固定在 `requirements.txt` 中。完成应用安装后可离线执行自检、客户端回环与测试，无需模型凭据。检索子系统未接入，不属于本次运行依赖。

## 2. 逐项说明与边界

### 2.1 框架与编排：两套 Core，两种用法

论衡刻意把「确定性规则」与「模型语义审查」分成两条链路，各自对应一种 openJiuwen 编排形态：

| 链路 | 编排形态 | 谁执行 | 是否调用模型 |
| --- | --- | --- | --- |
| 五项确定性核验 + 作者在环 | WorkSwarm SwarmFlow（`workswarm 0.2.7` / `openjiuwen 0.1.19` 独立环境） | `openjiuwen.agent_teams.workflow.engine` 原生运行时 | **否**（`runtime.model_calls = 0`） |
| 语义审查 / 范围外反证 | `openjiuwen.core.workflow` 图（应用环境 `openjiuwen 0.1.19.post2`） | SDK `WorkflowComponent` 节点 | 语义与裁决节点**是**（需凭据） |

两条链路共享同一套确定性内核（`prototype/engine.py`），所以「WorkSwarm 跑出来的规则结果」和「MCP 工具跑出来的规则结果」逐字段一致——这正是 `demo/prototype/tests/test_mcp_service.py` 断言的内容。

WorkSwarm 侧的实际执行证据（`demo/evidence/workswarm_runtime_validation.json`）记录了：真实引擎 `openjiuwen.agent_teams.workflow.engine`、能力集 `map_parallel / phase / human / journal / wal_resume`、`service_deployed: false`、`model_calls: 0`、网络策略 `external-disabled; loopback-only for asyncio IPC`。同一份证据也写明了边界：「四项确定性规则工具与人工回应；未部署 WorkSwarm Web 服务，未运行模型角色辩论。」该记录早于数值一致性规则的接入；当前源码返回的边界文字是“五项确定性规则工具与人工回应……”，证据文件将在下次验收时刷新。除此之外本表与它保持一致，不多宣称一个字。

### 2.2 记忆子系统（`openjiuwen.core.memory`）：存在，但本次未接入

本机在 `demo/.venv`（`openjiuwen 0.1.19.post2`）真实导入探查，结论如下：

- 模块可导入，公开 API 为 `LongTermMemory`、`MemoryEngineConfig`、`AgentMemoryConfig`、`MemoryScopeConfig`。
- `LongTermMemory.register_store(kv_store, vector_store=None, db_store=None, embedding_model=None, message_store=None)`：**`kv_store` 必填**，向量库、数据库、消息库、嵌入模型均为可选但缺一不可用于语义记忆。
- `MemoryScopeConfig` 需要 `model_cfg`（LLM）、`model_client_cfg`、`embedding_cfg`（嵌入服务）三项配置；`MemoryEngineConfig` 还带 `crypto_key`。
- `LongTermMemory` 的语义检索路径会走 `APIEmbedding(config=config.embedding_cfg)`，即**必须**有一个可用的嵌入服务。

**为什么本次未接入**：论衡的跨轮次状态是「审计包 + 事件链 + 本地会话文件」，不需要 LLM 抽取的语义记忆；要接上 `core.memory` 就必须额外部署嵌入服务与持久化存储，这既超出本作品的本地优先边界，也会让「确定性可复算」的承诺打折。因此本作品**没有**使用它，这里如实标注为「未接入」。导入探针本身是成功的，所以这一行不是「装不上」，而是「不适用且未接入」。

### 2.3 多智能体团队：用了 WorkSwarm 团队运行时，没用 `core.multi_agent`

- **实际用的**：`openjiuwen.agent_teams.workflow.engine`（随 `workswarm 0.2.7` 在独立环境中安装）。论衡的「五项并行规则核验 → 作者补证 → 定向复核 → 结果交付」是这套引擎真实执行的，`prototype/swarm_worker.py` 里 `HumanOnlyBackend` 实现了 SDK 规定的 `AgentBackend` 扩展点，用于接管 `human` 节点的人工会话。
- **没用的**：`openjiuwen.core.multi_agent`。本机导入探针成功（`create_agent_team_session(session_id=None, envs=None, team_id='agent_team', source_metadata_enabled=True, kv_cache_runtime=None)` 可调用），但本作品没有把它接进任何链路，所以标注为「未接入」。
- 需要说清的一点：本作品**没有**做「多模型专家辩论」。`node_type='human'` 的节点是人工会话，不是模型 Agent；五项规则输出对应 `tool_completed` 日志。本作品不把规则执行包装成「专家辩论」来宣传。

### 2.4 知识库检索：SDK 检索装不上，自建 BM25

- `openjiuwen.core.retrieval` 在 `demo/.venv` 中**导入即失败**：`ModuleNotFoundError: No module named 'chromadb'`（其 `lazy_load` 在导入属性时触发 `ChromaIndexer` 导入）。`chromadb` 未在 `demo/requirements.txt` 中声明，本机也未安装。
- 论衡的范围外反证因此**自建**本地检索：`prototype/counterevidence.py` 的 `tokenize` + 滑窗 + BM25（`k1=1.5`、`b=0.75`、`top_k=4`），证据文件里 `retrieval.method` 字段即为 `"BM25"`。
- 这一行标「未接入」，指的是**没有使用 SDK 的检索组件**；本地检索本身是已实测的确定性能力。

### 2.5 工具层：MCP 工具服务（本作品新增）

这是本次为「生态使用可复现」新增的部分，细节如下。

**暴露的 6 个工具**（服务名 `lunheng-audit`，版本 `1.1.0`，传输 `stdio`，不占用端口）：

| 工具名 | 等价的本地直接调用 | 返回结构 |
| --- | --- | --- |
| `lunheng_check_data_integrity` | `prototype.engine.audit_role('data', doc)` | `{id, name, method, findings, checks}` |
| `lunheng_check_statistics` | `prototype.engine.audit_role('statistics', doc)` | 同上 |
| `lunheng_check_claim_scope` | `prototype.engine.audit_role('scope', doc)` | 同上 |
| `lunheng_check_references` | `prototype.engine.audit_role('references', doc)` | 同上 |
| `lunheng_check_numeric_consistency` | `prototype.engine.audit_role('ledger', doc)` | 同上，另含 `ledger_hash`、`ledger_stats`、`pairs_not_compared`、`limitations` |
| `lunheng_compute_facts` | `prototype.computed_facts.compute_facts(doc)` | `{schema_version, input_hash, facts, boundary, facts_hash}` |

**输入 schema**：每个工具都接受一个名为 `input` 的对象，即稿件文档本身（`manuscript` + `experiment` 必填，`references` 可选）。schema 用显式 JSON Schema 写清（段落 id/text、测试行 id/y_true/y_pred ∈ {0,1}、`reported_accuracy` 0–1、`reported_accuracy_decimals` 0–12、`claim_scope` 枚举等），与 `prototype/engine.py` 的 `validate_input` 规则一一对应。运行时类型保持 `dict`，文档**原样**转交引擎，因此 MCP 封装不会改变语义。

**返回规范化**：规则结果里含 float。工具返回前统一过一遍 `prototype/json_values.py` 的 `transport_numbers`（整值 float → int），与浏览器端哈希口径一致，避免「同一份材料在两端算出不同哈希」。引擎内部本来已经做过同一规范化，此处是幂等的边界再确认。

**隔离性（已实测）**：
- 服务进程启动时丢弃凭据类环境变量（`*_API_KEY` / `*_TOKEN` / `*_SECRET` / `*_PASSWORD` / `*_CREDENTIAL`），只记录被移除的**变量名**；
- 进程内禁用外网连接（`socket.connect` / `connect_ex` / `create_connection`），只保留 asyncio 在 Windows 上自建的回环 socket pair；
- 不读取、不写入、不返回任何凭据。

**MCP 客户端实测**：`demo/prototype/tests/test_mcp_service.py` 用 `fastmcp.Client` 通过 stdio **真实拉起 `demo/tools/serve_mcp.py` 子进程**，对 6 个工具逐个调用，并断言：
1. 工具清单与预期完全一致（名称、描述、`required: ["input"]`、输入 schema 结构）；
2. 每个工具的返回与直接调用 `engine.audit_role` / `compute_facts` 的结果**逐字段相等**，且 `type` 严格一致（`1` 与 `1.0` 视为不同），`json.dumps(sort_keys=True)` 的字节完全相同；
3. `facts_hash` / `input_hash` 跨传输不变；
4. 非法输入被**拒绝**（返回 `is_error`）而不是崩溃，且拒绝之后服务仍然存活、正常调用仍返回正确结果；
5. 返回内容不含任何凭据形态的字符串。

> 附注：`swarmflow` 这个导入名在 WorkSwarm 环境里**不是磁盘上的包**，而是 `openjiuwen.agent_teams.workflow.engine.facade` 在导入时注册到 `sys.modules['swarmflow']` 的门面模块（SDK 源码 `loader.py` 注释明确写了这一点）。本清单因此把「SwarmFlow 算子」记在 `workswarm 0.2.7` / `openjiuwen 0.1.19` 名下，而不是虚构一个 `swarmflow` 包。

### 2.6 模型服务

- 实际使用：MiniMax-M3.1-Flash-Preview，走 Anthropic 兼容协议（`https://api.minimaxi.com/anthropic`），由官方 `anthropic` SDK 1.15.0 发起；单轮、`max_retries=0`、不保留推理内容、异常只暴露数字状态码而不回显响应体或请求头。
- 实测证据：2026-10-19 的 live 批次 `provider_calls_started: 10 / provider_calls: 10`，逐案记录模型标识 `MiniMax-M3.1-Flash-Preview` 与 token 用量；另有公开论文范围扩展与 V2 复核的完整留档。
- 边界：**语义审查与反证裁决的模型调用需要联网 + 本机凭据**（凭据由 `tools/configure_model.ps1` 或 `LUNHENG_API_KEY` 配置，本作品不在任何文件中写入凭据，也不回显凭据）。确定性核验链路（WorkSwarm 规则、MCP 工具）**完全不调用模型**。
- 官方 Pangu / Qwen / DeepSeek：**未接入**。适配器只接受 MiniMax 的 Anthropic 兼容协议，传入其它 provider 会被 `_configuration` 拒绝。

## 3. 评委可复现路径

在 `demo` 目录执行（Windows PowerShell；Linux/macOS 把 `.venv\Scripts\python.exe` 换成 `.venv/bin/python`）：

```powershell
# 1) 环境与生态探针：打印应用包版本 + WorkSwarm 真实运行时状态（要求 WorkSwarm 环境已装）
.\.venv\Scripts\python.exe -B -X utf8 tools\check_environment.py --require-workswarm

# 2) 后端全量测试（本作品基线 409 项 + MCP 服务 13 项 = 422 项；仓库内其他任务的测试文件加入后总数会相应增加）
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s prototype/tests -p 'test_*.py'

# 3) MCP 工具服务自检：列出 6 个工具的名称、描述与完整输入 schema，然后退出
.\.venv\Scripts\python.exe -B -X utf8 tools\serve_mcp.py --check

# 4) MCP 客户端回环专项：stdio 真实拉起服务，逐字段比对直接调用结果
.\.venv\Scripts\python.exe -B -X utf8 -m unittest prototype.tests.test_mcp_service -v

# 5) openJiuwen Core 图编排专项：真实 Workflow 图跑五项规则与主席合并
.\.venv\Scripts\python.exe -B -X utf8 -m unittest prototype.tests.test_jiuwen -v

# 6) WorkSwarm SwarmFlow 真实运行时专项：并行规则核验 → 作者关口 → 定向复核 → 恢复
.\.venv\Scripts\python.exe -B -X utf8 -m unittest prototype.tests.test_swarmflow_runtime -v
```

补充两条不需要联网的证据查看命令：

```powershell
# 7) 真实 WorkSwarm 运行时验收记录（引擎名、能力集、模型调用数、网络策略、边界声明）
Get-Content evidence\workswarm_runtime_validation.json -Raw

# 8) 真实模型调用留档（10 次 provider 调用、模型标识、逐案 token 用量）
Get-Content evidence\v5_history\counterevidence_attempts\live_20261019T115419_068756Z\manifest.json -Raw
```

> 命令 1、6 需要先按 `demo/requirements-workswarm.txt` 在**独立虚拟环境**里安装 `workswarm==0.2.7`（不要装进应用环境），或设置 `LUNHENG_WORKSWARM_PYTHON` 指向已有解释器。缺失时相关集成测试会**显式跳过并写明原因**，不会伪装成通过——这是本仓库的既有惯例。
>
> 命令 3、4 需要 `fastmcp==3.4.9` 与 `mcp==1.30.0`（见 §1 末尾的依赖声明提示）。

## 4. 本清单明确不主张的内容

为免评审误读，以下内容本作品**没有**做，本表也不为其背书：

1. 没有部署 WorkSwarm Web 服务，也没有做 Leader 团队会话联调；
2. 没有做多模型专家辩论或交叉质询（`node_type='human'` 是人工会话，不是模型 Agent）；
3. 没有接入 DeepSearch、Agent Studio、SkillHub；
4. 没有接入 `openjiuwen.core.memory`（长期记忆）、`openjiuwen.core.retrieval`（SDK 检索）、`openjiuwen.core.multi_agent`（团队会话 API）；
5. 没有接入官方 Pangu / Qwen / DeepSeek 模型；
6. 没有声称 WorkSwarm 规则链路调用过模型（`model_calls = 0`），也没有把哈希说成外部签名或可信时间戳；
7. 本清单不包含任何科学质量结论或真实用户效果结论——那属于评测任务，不属于生态使用。


## 5. 2026-12-06 真实源稿与可复用资产

本轮新增安全多文件 LaTeX 工程读取，实际接入同一 Core 工作流和 SwarmFlow 人工关口；不是独立演示内核。真实 QASPER 工程经 `test_real_source_workflows.py` 完成 Core 初审/复核、SwarmFlow 暂停/重启/恢复、FastMCP stdio 和桌面 MCP 调用，模型调用为 0。

候选生态资产位于 `demo/ecosystem/research-source-audit/`，根级 `SKILL.md`、PNG 图标、Apache-2.0 许可、输入/评测参考和可运行示例齐全。Agentic Hub 发布页实际要求根级 SKILL.md 与 PNG，并由平台生成 plugin.yaml；本仓库不猜写未知字段。资产复用公开仓库的 CLI/MCP 入口，不复制核查算法。

`evidence/real_sources/asset_verification.json` 是独立临时消费目录中的真实执行记录：CLI 缺陷退出码 1、修复关闭 1 项、审计校验通过；FastMCP 和桌面 MCP 均先拒绝非法输入，再返回与直接规则调用一致的真实 QASPER 核查结果。该记录证明工程与传输一致性，不证明自然缺陷检出率或科学质量。

真实源稿评测分 4 个开发工程和 4 个冻结工程。开发组首次导入 3/4，修复 MARG 派生文本预算后为 4/4；冻结组导入、探针定位、检出、修复关闭和确定性均为 4/4，模型调用为 0。冻结组 CASIMIR 原稿有 1 张已确认工单，经工程复核为 large/small 测试集规模修饰未保留导致的疑似规则误报，详见 `evidence/real_sources/holdout_manual_review.json`；没有为改善已读冻结结果而现场调参。

**外部贡献状态**：本轮尚未在个人 GitHub/AtomGit 公开仓库发布，尚未发布 Agentic Hub，也未提交上游 issue/PR；不得把本地资产路径写成发布链接。执行外部发布前需账号、实际仓库地址与单独确认。
