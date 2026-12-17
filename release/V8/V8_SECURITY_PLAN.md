# 《论衡 LunHeng》V8.0 安全、隐私与数据完整性防护方案（V8_SECURITY_PLAN）

## 一、V8 十项强制安全不变量（继承并扩展 V7 18/18 基线）

| # | 安全要求 | V8 技术实现与强制边界 |
| :---: | --- | --- |
| 1 | **外部文献 URL 严格安全校验** | `open_research_provenance.py` 强制 `https://` 协议、域名精确白名单（`api.openalex.org`、`api.crossref.org`、`export.arxiv.org`、`eutils.ncbi.nlm.nih.gov`、`www.ncbi.nlm.nih.gov`、`api.semanticscholar.org`）、禁止内网/回环/链路本地/云元数据 IP（`127.0.0.0/8`、`10.0.0.0/8`、`169.254.169.254`、`::1`）、禁用 HTTP 重定向与环境代理信任。 |
| 2 | **禁止任意 URL 进入文件解析或网络访问** | 开放适配器仅接受经过正则校验的规范标识符（DOI / arXiv ID / PMCID / OpenAlex ID）或白名单 URL，非法输入立即抛出 `SecurityPolicyError` 并记录安全审计事件（0 外部请求发出）。 |
| 3 | **禁止未发表论文默认外传外部模型** | 继承 `allow_external_transmission=False` 硬默认值；未获作者显式二次勾选授权，任何 V7/V8 链路均不向外部 LLM 发送稿件内容。 |
| 4 | **禁止模型输出直接执行系统命令** | 继承 `VerbatimEvidenceRail` 工具白名单机制，所有开放研究/多模态/网络工具均为纯只读数据解析工具，绝不暴露 shell 或任意文件写工具。 |
| 5 | **禁止模型直接修改用户原稿** | 仅允许生成只读建议或内存沙盒 `.patch` 预览，原稿快照按 SHA-256 不可变存储。 |
| 6 | **禁止模型直接关闭高风险工单或写入确认事实** | 确定性工单仅可经确定性复核变更；项目知识空间 `confirmed_fact` 维持服务端 `HTTP 403` 作者独占门禁。 |
| 7 | **全链路不可变审计记录** | 每次开放数据拉取（含缓存命中、超时、限流、策略拦截）、多模态解析与证据网络推理均写入 `open_research_audit_log`（SQLite WAL）并保留内容 SHA-256。 |
| 8 | **数据库迁移可回滚且自动备份** | V8 开放缓存使用独立库 `open_research_cache.sqlite3`（对 V7 库零修改）；后续任何 V8 增量表迁移须先生成带时间戳的 `.bak` 备份并提供回滚脚本。 |
| 9 | **V7 数据与接口 100% 向前兼容** | 所有 V8 HTTP 端点挂载于 `/api/v8/*`，所有 V7 `/api/v7/*`、`/api/v6/*` 与 CLI/MCP 契约保持完全兼容。 |
| 10 | **文件导入失败与资源耗尽隔离** | 延续 SVG/XXE 拦截、25 MB / 25 MP 像素上限、ZIP 成员/解压体积上限与纯标准库轻量 PNG/JPEG 字节界限校验；任何解析异常均原子回滚，绝不损坏既有项目数据库。 |

---

## 二、付费墙与许可合规红线

- 严禁绕过付费墙、登录墙、Cookie/Session 认证或机器人验证机制。
- 严禁批量抓取未明确授予开放获取许可的出版商全文；PMC Open Access 仅允许提取明确标注开放许可（如 `CC BY` / `CC0` / `CC BY-SA`）的文献全文，其余一律归类为 `metadata_only` 或 `unavailable_restricted` 并明确告知用户需自行提供合法授权全文。
