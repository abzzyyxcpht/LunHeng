# 《论衡 LunHeng》V8.0 Round 4.1 — 临时文件安全清理与防误删审计报告

- **清理时间（UTC）**：`2026-12-18T09:31:07.616537Z`
- **清理脚本**：[`demo/tools/cleanup_v8_round4_1.py`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/demo/tools/cleanup_v8_round4_1.py)
- **机读清理回执**：[`v8-round4-1-cleanup-receipt.json`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/v8-round4-worktree/release/V8-Round4/Final-Certification/v8-round4-1-cleanup-receipt.json)
- **严格作用域**：**仅限 `v8-round4-worktree/` 内部临时缓存与自动化测试残留**（绝不触碰 V7.0.0、V8 R1/R2/R3、其他 Git worktree、正式比赛提交包、用户科研数据、凭据、`demo/evidence/` 基准数据及 `release/V8-Round4/` 交付物）

---

## 1. 清理前后空间统计与分类清单

| 指标 | 清理前 | 清理后 | 回收空间 |
|---|---:|---:|---:|
| `v8-round4-worktree/` 总字节数 | `564,017,712` B (`537.89 MB`) | `553,293,268` B (`527.66 MB`) | **`10,724,444` B (`10.23 MB`)** |

| 清理类别 | 清理数量 | 回收字节数 | 典型清理项 |
|---|---:|---:|---|
| Python 字节码缓存目录 (`__pycache__`) | `7` | `7,582,790` B (`7.23 MB`) | `demo/prototype/__pycache__`、`demo/prototype/tests/__pycache__`、`demo/tools/__pycache__` 等 |
| 散落字节码文件 (`*.pyc` / `*.pyo`) | `0` | `0` B | 无残留 |
| Pytest 缓存目录 (`.pytest_cache`) | `2` | `65,558` B (`64.0 KB`) | `.pytest_cache`、`demo/.pytest_cache` |
| 独立工作树内自动化测试临时库 (`demo/.local/`) | `10` | `3,076,096` B (`2.93 MB`) | 本 worktree 测试产生的 10 个临时 SQLite 文件（独立于正式用户数据目录） |
| 清理错误数 (`errors`) | `0` | — | `clean_ok: true` |

---

## 2. 防误删核查与清理后复测结果

1. **防误删确认**：
   - `release/V7/`（`360/360` SHA-256）、`决赛交付/DEMO-不爱吃冻梨队-论衡.zip`（`51b74607...`）、根目录 V7 `论衡.exe` / `论衡安装程序.exe` / `论衡-Windows-x64-免安装.zip` / `LunHeng-Portable/` 100% 完好未动；
   - `v8-worktree/`、`v8-round3-worktree/`、`release/V8-Round3/`（`35/35` SHA-256）100% 完好未动；
   - `release/V8-Round4/` 全部报告、机读回执、5 视口截图、7 套 Hub ZIP、上游补丁及 Windows 双形态正式发行物 100% 完好保留。
2. **清理后零缓存烟测**：
   - 使用 `PYTHONDONTWRITEBYTECODE=1 python -B -m pytest -q -p no:cacheprovider prototype/tests/test_v8_round4_api_and_cli.py prototype/tests/test_v8_round4_long_task_center.py` 复测：**`10 passed in 23.59s`**；
   - 复测后全工作树扫描残留缓存目录：**`leftover_cache_dirs = 0`**。
