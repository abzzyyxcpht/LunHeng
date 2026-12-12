---
name: verbatim-evidence-rail-plugin
description: openJiuwen 原生框架级 AgentRail 护栏插件：在 ReActAgent / ReActAgentEvolve 工具调用与模型响应生命周期内强制执行逐字原文引文校验（拦截 span_unbound 幻觉）、工具白名单、调用预算上限、密钥脱敏与权限边界守护。零 UI 依赖，可跨科研审稿、合同合规审查、财报问答、病历核查复用。
---

# VerbatimEvidenceRail — openJiuwen 逐字证据护栏插件

详见同目录 `README.md`、`plugin.json` 与 `verbatim_evidence_rail.py`。

## 快速接入

```python
from verbatim_evidence_rail import VerbatimEvidenceRail

rail = VerbatimEvidenceRail(
    paragraphs=[{"id": "P1", "text": "原文段落..."}],
    allowed_tools={"inspect_span", "search_text"},
    max_tool_calls=8,
)
await agent.register_rail(rail)
```

## 独立离线验证

```bash
python scripts/verify_plugin.py --output verification.json
```

公开仓库：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
