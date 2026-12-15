---
name: academic-citation-connector
version: 2.0.0
description: openJiuwen 标准化外部学术引文与元数据连接器（Connector v2.0.0 / LunHeng V7）：统一封装 Crossref DOI REST API、arXiv Atom API 与 OpenAlex 元数据查询，内置 V7 五级访问权限分类（open_fulltext / user_authorized_fulltext / abstract_only / metadata_only / restricted_access）、付费墙零绕过与防 SSRF 护栏、零重定向限流传输、SHA-256 元数据校验值、字段级比对与“元数据≠全文支持”诚实边界，并一键导出原生 openjiuwen LocalFunction 工具。
---

# AcademicCitationConnector v2.0.0 — openJiuwen 学术引文元数据连接器

详见同目录 `README.md`、`connector.json` 与 `academic_citation_connector.py`。

## 快速接入 openJiuwen Agent

```python
from academic_citation_connector import (
    AcademicCitationConnector,
    classify_access_tier,
    guard_paywall_non_bypass,
)

connector = AcademicCitationConnector()
for tool in connector.as_openjiuwen_tools():
    agent.ability_manager.add_ability(tool)
```

## 独立离线验证（零联网 / 零密钥）

```bash
python scripts/verify_connector.py --output ../../evidence/ecosystem/connector_verification.json
```

公开仓库：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
