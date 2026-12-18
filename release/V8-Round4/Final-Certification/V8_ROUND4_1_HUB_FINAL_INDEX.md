# 《论衡 LunHeng》V8 Round 4.1 — openJiuwen Agentic Hub 7 套资产最终认证索引

- **本地包目录**：`release/V8-Round4/ecosystem_hub_packages/`
- **独立洁净沙箱审计脚本**：`demo/tools/audit_v8_round4_ecosystem.py`
- **机读审计回执**：`release/V8-Round4/validation/v8-round4-ecosystem-receipt.json`（`part_c3.passed = true`，`7/7 PASS`，0 密钥 / 0 本地路径 / 0 缓存残留 / 0 zip-slip）
- **发布平台**：`https://agentichub.openjiuwen.com/`

---

## 1. 发布生命周期六态严格区分表

> 严格区分六种状态：**本地构建完成** / **洁净环境验证完成** / **已登录待上传** / **已正式上传** / **平台审核中** / **已发布**。无平台线上回执前，绝不标写“已上传”或“已发布”。

| 顺序 | 资产 ID | 类型 | 版本 | 大小 (Bytes) | SHA-256 | CRC/元数据/依赖/示例/许可证/安全 | 洁净环境验证 | 当前真实发布阶段 |
|---:|---|---|---|---:|---|---|---|---|
| 1 | `verbatim-evidence-rail-plugin` | Plugin | `2.0.0` | 103,563 | `1c5753c1841c3f6da8346577e88c86c23b7aefddcc00496f6386d4137147c5c2` | 完整（Apache-2.0 · 0 泄漏） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 2 | `research-source-audit` | Skill | `2.0.0` | 99,400 | `c5d6986201a508353b40b83260a4a166f042d150e0d4065745ef4ff5578645b3` | 完整（CLI/FastMCP/Native MCP 6 工具对等） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 3 | `scientific-quality-v2-skill` | Skill | `1.0.0` | 101,330 | `c1e0c6d90a26e47d1369a0a578fb394b0efaae04ece632de033eebce63ee2b2b` | 完整（5 学科 + A/B/C + 3 `LocalFunction`） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 4 | `evidence-gated-review-swarm` | SwarmSkill | `2.0.0` | 99,402 | `c81e3a4a280a58704336186b03b17ee5ec223ccf54fe29d84b8c5b654e4c4952` | 完整（`.workswarm-venv` 隔离实跑，WAL 复用 0 重复调用） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 5 | `academic-citation-connector` | Connector | `2.0.0` | 103,543 | `038081d9ae370a2a311a4daf222d42fcd27bbc06537f7e13a1423873df13925e` | 完整（5 级权限 + 防 SSRF + 付费墙零绕过） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 6 | `scientific-reproducibility-expert` | Expert | `2.0.0` | 111,653 | `51a0cddcd8e4d7bc247ba676f4ed139d145bbdda3387089c74ff57e5b7a58a09` | 完整（有理数混淆矩阵 + 4 `LocalFunction`） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |
| 7 | `research-audit-expert-team` | Expert Team | `2.0.0` | 95,264 | `2e8882fce0d326185c1a9ac786d9b3f5ed3dab99c1dedbb942e219019bc38e2b` | 完整（Track A 5 + Track B 4 一票否决） | **洁净环境验证完成** (`exit=0`) | **`Pending Manual Upload`**（待本人登录上传） |

详细上架表单文案（目标受众、依赖、接口入口、安全边界）见上级目录 `release/V8-Round4/V8_ROUND4_HUB_RELEASE_INDEX.md`。

---

## 2. 复赛截止前人工上架与催审 SOP（截止 `2026-12-27 23:59`）

1. **逐一上传**：登录 `https://agentichub.openjiuwen.com/`，按上表顺序 `1 → 7` 上传 `release/V8-Round4/ecosystem_hub_packages/` 中的 7 份 ZIP（单包仅 ~95–112 KB，全部已通过洁净沙箱 `exit=0` 与零密钥/零路径扫描）。
2. **群内催审模板**（平台常规审核 1–3 天，官方群支持上传后直接 `@钟智茵` 提交审核清单以加快入库，确保 12 月 28 日统计生态贡献分前入账）：
   ```text
   @钟智茵 老师好，【不爱吃冻梨队】《论衡 LunHeng》已完成 7 套覆盖全部 6 大类的生态资产上传，辛苦帮忙推动审核，谢谢老师！
   1. verbatim-evidence-rail-plugin (Plugin v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   2. research-source-audit (Skill v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   3. scientific-quality-v2-skill (Skill v1.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   4. evidence-gated-review-swarm (SwarmSkill v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   5. academic-citation-connector (Connector v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   6. scientific-reproducibility-expert (Expert v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   7. research-audit-expert-team (Expert Team v2.0.0) — asset_id: <粘贴> — 审核链接: <粘贴>
   ```
3. **材料标注原则**：已审批通过的注明“已审核发布 + 平台链接”，仍在审核中的诚实注明“已提交待审核 + `asset_id` + 审核链接”。
