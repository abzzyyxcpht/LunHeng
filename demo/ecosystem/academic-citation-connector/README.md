# AcademicCitationConnector v2.0.0（openJiuwen 标准化连接器 · LunHeng V7）

面向科研文献核查、基金申报书审核、专利现有技术比对与知识库引文治理的 **零 UI 依赖、跨领域可复用连接器（Connector）**。

## 核心能力
1. **多源标准化连接**：支持 **Crossref DOI**、**arXiv Atom XML** 与 **OpenAlex Works** 三类权威公开文献元数据接口，支持自定义注入 `transport` 以在企业内网代理或离线单测中无缝复用。
2. **V7 五级访问权限分类（`classify_access_tier`）**：显式区分 `open_fulltext` / `user_authorized_fulltext` / `abstract_only` / `metadata_only` / `restricted_access`，严格隔离本地授权全文与开放获取全文的再分发边界。
3. **付费墙零绕过与纵深防 SSRF 护栏（`guard_paywall_non_bypass`）**：严格正则规范化 DOI / arXiv ID，阻断任意 URL 注入、内网/云元数据 IP、未授权镜像站点与付费墙绕过请求；HTTP 客户端强制禁用 3xx 重定向并施加单包 2 MiB 与总超时上限。
4. **可审计字段比对**：自动规范化对比标题、出版年份、第一作者等元数据，返回明确状态（`metadata_match` / `metadata_mismatch` / `not_found` / `unavailable` / `invalid`）及稳定 SHA-256 `metadata_hash`。
5. **诚实边界契约**：每条核查记录强制声明 `full_text_status` 与 `support_status`，严禁将“元数据存在”或“受限付费墙文献”误报为“全文支持论点”。
6. **一键挂载 openJiuwen Agent**：调用 `connector.as_openjiuwen_tools()` 即可生成原生 `openjiuwen.core.foundation.tool.LocalFunction` 工具列表，直接注册到任意 `ReActAgent` / `ReActAgentEvolve`。
