# 《论衡 LunHeng》V8.0.0-rc.1 — 安全清理与资源恢复审计报告

- **清理检查时间（UTC）**：`2026-12-18T10:13:12.947952Z`
- **严格作用域**：仅限 `v8-round4-worktree/` 内部本轮验证新产生的临时状态（严禁触碰 V7.0.0、V8 R1/R2/R3、Round 4.1 `Final-Certification/`、全部原始回执、Benchmark 数据、7 套 Hub ZIP、Windows 正式双发行包及用户研究材料）

---

## 1. 本轮清理执行明细

| 检查类别 | 检测与清理结果 | 说明 |
|---|---|---|
| `__pycache__` / `.pytest_cache` / `*.pyc` | 清理 `0` 处（残留 **`0`**） | RC1 全程启用 `python -B` 与 `pytest -p no:cacheprovider`，实现零缓存污染 |
| 独立工作树内探针临时目录 (`demo/.local`) | 清理 `1` 处（`dot_local_exists: false`） | 为本轮 `jiuwen_swarm.runtime_status()` 只读探针生成的临时子目录，清理后工作树彻底洁净 |
| 临时 HTTP/CLI 测试目录 | 自动销毁（残留 **`0`**） | 全部通过 `tempfile.TemporaryDirectory` 随上下文退出即时释放 |
| 后台遗留进程 | **`0`** 个本工作区测试/构建后台进程 | 所有命令均顺序同步结束并释放句柄 |

---

## 2. 强制保留项完整度复核

- **V7.0.0 正式提交版**（Tag `v7.0.0` / `76a39cdc` / `360/360` SHA-256 / 比赛 ZIP `51b74607...`）：**100% 完好未动**
- **V8 R1 / R2 / R3**（`73fc8bdd` / `a1463bb4` / `37ec5ae1` / `35/35` SHA-256）：**100% 完好未动**
- **V8 Round 4.1 正式认证交付物**（`feature/v8-round4-release-readiness` @ `c221eb04` / `63/63` + `15/15` SHA-256）：**100% 完好未动**
- **Windows 11 双形态正式发行包**（免安装 ZIP `199.85 MB` & NSIS 安装程序 `180.02 MB`）：**100% 完好且 SHA-256 一致**
- **7 套 Agentic Hub ZIP 资产与上游候选补丁**：**100% 完好未动**
- **RC1 独立交付目录 (`release/V8-Round4/RC1/`)**：全部治理文档、机读回执、16 份 `Competition-Package/` 材料与独立 `SHA256SUMS.txt` 完备封签。
