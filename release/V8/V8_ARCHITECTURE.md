# 《论衡 LunHeng》V8.0 Next Generation 系统架构与模块依赖设计（V8_ARCHITECTURE）

## 一、总体分层架构

V8 采用 **增量叠加、向后兼容 V7、双轨可信隔离** 架构，在不破坏任何 V1–V7 核心接口与 SQLite 表结构的前提下，在证据来源层、多模态理解层、跨论文推理层与交互工作台层完成能力跃迁。

```mermaid
flowchart TD
    UI["Web 工作台 / 原生桌面 WebView2 / CLI / FastMCP"] --> BRIDGE["v8_api_bridge.py & v7_api_bridge.py & server.py"]

    subgraph DirectionA["方向 A：开放科研数据验证引擎"]
        PROV["open_research_provenance.py\n(许可分级 / 来源可信度 / SHA-256 溯源 / 防绕过守卫)"]
        ADAPT["open_research_adapter.py\n(OpenAlex / Crossref / PMC OA / arXiv / 本地授权适配器\n限速 · 重试 · 断点恢复 · SQLite WAL 缓存)"]
        OBENCH["open_dataset_benchmark.py\n(独立开放科研验证集 · 分任务指标 · 零总分掩盖)"]
        ADAPT --> PROV
        OBENCH --> ADAPT
    end

    subgraph DirectionB["方向 B：多模态科研图表引擎 V2"]
        MMV2["multimodal_figure_v2.py\n(11类图表结构 · 5级数值溯源 · 五段图文联合推理\n纯标准库轻量 PNG/JPEG 降级器)"]
        MMV1["multimodal_figure_engine.py (V7 复用)\n(SVG/XXE 安全守卫 · 归档提取 · 光栅 CV)"]
        MMV2 --> MMV1
    end

    subgraph DirectionC["方向 C：跨论文科研证据网络 V2"]
        NETV2["cross_paper_network_v2.py\n(8层实体网络 · 6类非朴素冲突归因\n多信号独立性分析 · 渐进图谱查询)"]
        CPV1["cross_paper_evidence.py (V7 复用)\n(5级许可/支持 · 条件泛化 · 注入隔离)"]
        NETV2 --> CPV1
        NETV2 --> PROV
    end

    BRIDGE --> DirectionA
    BRIDGE --> DirectionB
    BRIDGE --> DirectionC
    DirectionA --> CACHE[("SQLite WAL\nopen_research_cache.sqlite3\n(独立增量库 · V7 零侵入)")]
    BRIDGE --> V7CORE["V7 不可变兼容基线\n(evidence_engine / agent_orchestrator_v6 / deep_quality / project_knowledge_space)"]
```

---

## 二、核心数据结构与认识论约束

### 2.1 开放数据访问与许可五态模型（`open_research_provenance.py`）
- `access_level` 严格分为：`metadata_only`、`abstract_only`、`open_fulltext`、`user_authorized_fulltext`、`unavailable_restricted`。
- 每条开放数据记录强制携带：`source_provider`、`canonical_id`（DOI / arXiv ID / PMCID / OpenAlex ID）、`license_spdx`、`license_url`、`fetched_at_utc`、`content_version`、`source_trust_tier`、`fetch_status`（`ok` / `cached` / `network_timeout` / `rate_limited` / `http_error` / `blocked_by_policy` / `unavailable`）及 `content_sha256`。
- **硬红线**：任何 `unavailable_restricted` 或 `metadata_only` 记录严禁输出“全文已验证”；网络超时/限流如实落盘状态，绝不静默伪造通过。

### 2.2 多模态图表 V2 五级数值恢复分层（`multimodal_figure_v2.py`）
| 级别标识 | 含义 | 允许的置信上限 | 强制标注 |
| --- | --- | :---: | --- |
| `pdf_embedded_vector` | PDF/SVG 内嵌原始矢量坐标与刻度直接映射 | `high`（刻度已校准时） | `vector_calibrated` |
| `structured_extractable` | 附带原始数据表/CSV/SVG `data-*` 结构化数据 | `high` | `structured_source` |
| `ocr_extracted` | 图像文字/数字标注 OCR 读取（易受字体噪点干扰） | `medium`（需人工复核） | `ocr_untrusted_needs_review` |
| `pixel_estimated` | 光栅像素坐标反推估算 | `medium_low`（必须附误差带 `±err`） | `pixel_estimated_not_raw_data` |
| `model_inferred` | 多模态模型辅助语义推断 | `low`（不可升级为确定事实） | `model_inferred_unverified` |

### 2.3 跨论文证据网络 V2 八层实体与六类冲突归因（`cross_paper_network_v2.py`）
- **8 类规范实体节点**：`Paper`、`Claim`、`Method`、`Dataset`、`Result`、`Figure`、`Citation`、`Evidence`（附带研究对象、样本群体、实验条件、研究设计、统计方法、研究局限、适用范围元数据）。
- **6 类非朴素冲突归因**（核心原则：**结果不同不一定意味着研究错误**）：
  1. `true_evidence_conflict`（同对象、同条件、同口径下方向或数值实质矛盾）
  2. `condition_difference`（实验条件/剂量/超参/时间窗口差异导致的表面差异）
  3. `population_difference`（研究对象/人群/语种/领域分布不同）
  4. `method_difference`（研究设计、测量工具或基线模型不同）
  5. `statistical_definition_difference`（指标口径如 Macro-F1 vs Micro-F1、置信区间或显著性阈值差异）
  6. `indeterminate`（披露信息不足，无法判断差异根源）
- **多信号证据独立性判定**：综合评估 `dataset`、`sample_source`、`cohort`、`timeframe`、`method`、`authors_affiliations`、`explicit_reuse_disclosure` 七类信号；仅当具多维重叠或明确披露复用才判 `non_independent`，仅作者同名或信息缺失时强制返回 **`独立性未确认`（`independence_unconfirmed`）**。

---

## 三、数据库兼容性与回滚设计

- V8 第一轮将开放数据缓存与审计轨迹存放在独立 SQLite WAL 库 `demo/.local/open_research_cache.sqlite3`，**对 V7 的 `projects.sqlite3`、`sessions.sqlite3`、`experience.sqlite3`、`agent_tasks.sqlite3`、`v6_benchmarks.sqlite3` 零表结构修改、零破坏性迁移**。
- 未来 Phase 4–6 如需扩展项目库字段，严格采用可回滚增量表（`CREATE TABLE IF NOT EXISTS v8_*`）并在执行前自动创建时间戳备份快照。

---

## 四、V8 新增 HTTP API 与 CLI 入口（全部增量，V7 零破坏）

| 入口 | 路径 / 命令 | 能力 |
| --- | --- | --- |
| **开放科研适配器 API** | `POST /api/v8/open-research/fetch`、`GET /api/v8/open-research/provenance` | 按 DOI/arXiv/PMCID/OpenAlex 查询开放记录（离线缓存优先或显式授权实时请求）、查看来源许可与审计链 |
| **多模态图表 V2 API** | `POST /api/v8/figures/v2/analyze` | 11 类图表结构识别、5 级数值溯源、五段图文联合推理与纯标准库便携降级分析 |
| **跨论文证据网络 V2 API** | `POST /api/v8/evidence-network/v2` | 8 层科研证据网络构建、6 类冲突归因、多信号独立性分析与渐进式分页图谱查询 |
| **V8 独立基准 API** | `GET /api/v8/benchmarks/overview`、`POST /api/v8/benchmarks/run` | 运行独立的开放科研数据 / 多模态 V2 / 跨论文网络 V2 基准并分任务回报指标 |
| **V8 CLI 子命令** | `v8-open-verify`、`v8-figures-v2`、`v8-evidence-network`、`v8-benchmark` | 离线/显式授权终端一键执行并输出结构化 JSON |
