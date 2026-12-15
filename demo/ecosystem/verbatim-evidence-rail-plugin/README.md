---
name: verbatim-evidence-rail-plugin
kind: plugin
version: 2.0.0
license: Apache-2.0
repository: https://github.com/abzzyyxcpht/LunHeng
description: openJiuwen 原生框架级 AgentRail 护栏插件（v2.0.0 / LunHeng V7）：在 ReActAgent / ReActAgentEvolve 工具调用与模型响应生命周期内强制执行逐字原文引文校验（拦截 span_unbound 幻觉）、多模态图表主张与 OCR 不可信溯源护栏（image_estimated_value）、工具白名单、调用预算上限、密钥脱敏与权限边界守护。零 UI 依赖，可跨科研审稿、合同合规审查、财报问答、病历核查复用。
---

# VerbatimEvidenceRail v2.0.0 — openJiuwen 逐字与多模态证据护栏插件

## 解决什么通用问题

任何基于 `openjiuwen.core.single_agent.ReActAgent` 或 `ReActAgentEvolve` 的文档核查 / 审稿 / 财报 / 法务智能体，都面临四类共性风险：
1. **引文幻觉**：模型声称“原文第 3 段指出……”，但该句并不存在于对应段落中；
2. **多模态 OCR 越权与图表提示词注入（v2.0.0 V7 新增）**：将图像/OCR 读数误当确定性事实关闭规则工单，或受图表内隐藏指令诱导篡改一致判定；
3. **工具失控与越权调用**：循环调用工具耗尽预算，或越权调用未授权工具；
4. **权限越界结论**：模型擅自声明“已自动结案 / 保证录用 / 构成造假”等超越辅助审查职责的结论。

`VerbatimEvidenceRail` 继承自原生 `openjiuwen.core.single_agent.rail.AgentRail`，以 **2 行代码挂载**到任意 openJiuwen Agent，在框架回调层（`before_tool_call` / `after_tool_call` / `before_model_call` / `after_model_call` / `after_invoke`）透明执行强制审计，并提供独立的 `audit_figure_claim_grounding()` 多模态护栏函数，不依赖任何前端 UI 或特定业务数据库。

## 快速接入（2 行代码）

```python
from verbatim_evidence_rail import VerbatimEvidenceRail, audit_figure_claim_grounding

paragraphs = [
    {"id": "P1", "text": "The held-out test set contains 1,062 article pairs.", "source_path": "paper.tex"},
    {"id": "P2", "text": "Clause 4.2 caps vendor liability at 12 months of fees.", "source_path": "msa.docx"},
]
rail = VerbatimEvidenceRail(
    paragraphs=paragraphs,
    allowed_tools={"inspect_span", "search_text"},
    max_tool_calls=6,
)
await agent.register_rail(rail)

# V7 多模态图表与 OCR 不可信溯源护栏：
fig_audit = rail.audit_figure_claims(
    figure_claims=[{"figure_id": "Fig1", "source_type": "ocr", "ocr_text": "AUC 0.91"}],
    figures_by_id={"Fig1": {"caption": "Figure 1: ROC curves across test cohorts."}},
)
# 调用结束后读取结构化审计报告：
audit = rail.report.to_dict()
```

## 可复用跨场景示例

- **科研预审（含多模态图表）**：验证每条审稿引文与图注逐字子串；强制为 OCR/视觉提取值标注 `image_estimated_value` + `untrusted`，拦截 OCR 关闭确定性工单或写入 `confirmed_fact` 记忆，并隔离图表内提示词注入。
- **合同法务审查**：自定义 `forbidden_patterns` 禁止模型代签或给出“具备完全法律效力”的越权承诺，强制条款引文逐字锚定。
- **财报审计问答**：校验每条数字引文与图表读数溯源边界，超预算自动熔断工具循环。

## 独立离线自检

无需 API 密钥或前端环境，直接运行自检脚本验证原生 `openjiuwen.core.single_agent.rail.AgentRail` 生命周期与 v2.0.0 多模态护栏能力：

```bash
python scripts/verify_plugin.py --output verification.json
```
