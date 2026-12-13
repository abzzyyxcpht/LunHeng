---
name: scientific-reproducibility-expert
description: openJiuwen 科研统计与可复现性审查专家（Expert）：零 UI 依赖，内置精确有理数混淆矩阵复算与舍入区间核验（accuracy/precision/recall/F1/specificity）、样本划分守恒与重叠泄漏检测、子集限定词口径消歧护栏（精准识别 CASIMIR 风格的 large test / small test、dev / test、train / validation、full / subset 避免误报），并一键导出 3 个原生 openjiuwen LocalFunction 工具与专家人格契约。
---

# ScientificReproducibilityExpert — openJiuwen 科研统计与可复现性审查专家

详见同目录 `README.md`、`expert.json` 与 `reproducibility_expert.py`。

## 快速接入 openJiuwen Agent

```python
from reproducibility_expert import build_openjiuwen_expert_tools, get_expert_profile

profile = get_expert_profile()
for tool in build_openjiuwen_expert_tools():
    agent.ability_manager.add_ability(tool.card, tool)
```

## 独立离线验证（零联网 / 零密钥）

```bash
python scripts/verify_expert.py --output ../../evidence/ecosystem/expert_verification.json
```

公开仓库：`https://github.com/abzzyyxcpht/LunHeng`（Apache-2.0）。
