---
name: academic-citation-connector
description: openJiuwen 标准化外部学术引文与元数据连接器（Connector）：统一封装 Crossref DOI REST API、arXiv Atom API 与 OpenAlex 元数据查询，内置防 SSRF 标识校验、零重定向限流传输、SHA-256 元数据校验值、字段级比对（标题/年份/作者）与“元数据≠全文支持”诚实边界，并一键导出原生 openjiuwen LocalFunction 工具供 ReActAgent / WorkSwarm 接入。
---

# AcademicCitationConnector — openJiuwen 学术引文元数据连接器

详见同目录 `README.md`、`connector.json` 与 `academic_citation_connector.py`。

## 快速接入 openJiuwen Agent

```python
from academic_citation_connector import AcademicCitationConnector

connector = AcademicCitationConnector()
for tool in connector.as_openjiuwen_tools():
    agent.ability_manager.add_ability(tool)
```

## 独立离线验证（零联网 / 零密钥）

```bash
python scripts/verify_connector.py --output ../../evidence/ecosystem/connector_verification.json
```

公开仓库：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
