# 发布与社区贡献状态

- 本地资产：已真实运行 `scripts/verify_asset.py`，证据为 `demo/evidence/real_sources/asset_verification.json`。
- 个人 GitHub/AtomGit：当前工作区没有 remote；正式使用前须由团队提供并核验真实公开地址。
- Agentic Hub：尚未发布。发布页要求根级 SKILL.md 和 PNG 图标，平台生成 plugin.yaml 并打包。
- 上游 issue/PR：尚未提交。只有在当前官方分支独立重现问题、给出最小复现和预期行为后才允许提交；不得为填表制造链接。
- 2026-12-06 实测：官方 agent-core develop `b9e172dcbb6529280b9c515673f98cae183d9c2f` 在未安装 chromadb 的应用环境中可正常导入 `openjiuwen.core.retrieval`。既有旧版导入失败没有在当前代码上复现，因此未据此提交 issue 或 PR。
