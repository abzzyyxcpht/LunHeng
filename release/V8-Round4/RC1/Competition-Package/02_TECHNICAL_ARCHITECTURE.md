# 02｜《论衡 LunHeng》技术架构说明

## 1. 分层系统架构

```mermaid
flowchart TB
  subgraph UI["交互与交付层（现代冷调中性色 · 零第三方重框架）"]
    W["原生 Web 工作台 (6 标签持久化零闪烁 .v8w-shell)"]
    D["Windows 原生桌面端 (MinGW-w64 论衡.exe + Tkinter/WebView2)"]
    C["CLI 工具链 (prototype.cli)"]
    M["FastMCP / Native stdio MCP (6 确定性工具)"]
  end

  subgraph API["本地环回网关与安全防线 (127.0.0.1)"]
    S["server.py + v8_api_bridge.py"]
    SEC["Host/Origin 校验 · SSRF 白名单 · XXE/SVG/ZIP炸弹拦截 · HTTP 403 作者主权门禁"]
  end

  subgraph CORE["双轨科研智能体内核 (openJiuwen + 自主引擎)"]
    TA["Track A 确定性内核: 解析/有理数复算/5 学科规则/A-B-C 统计/多模态 5 级溯源/跨论文 5 级权限"]
    TB["Track B 智能体编排: openJiuwen Agent Core + VerbatimEvidenceRail + WorkSwarm SwarmFlow 一票否决"]
    LT["HyperAgent 长期任务中心: 9 态 SQLite WAL · 断点零重复恢复 · 状态驱动跟进 · 受治理经验"]
    MR["异构模型韧性网关 V4: 6 供应商 9 契约 · 10 故障降级 · 隐私脱敏 · 0 密钥泄露"]
  end

  subgraph STORE["程序/数据严格分离存储层 (LUNHENG_DATA_DIR)"]
    DB["9 个隔离 SQLite WAL 数据库 + 防篡改触发器 + SHA-256 链式审计日志"]
    DP["Windows DPAPI 本机加密凭据（工作区外）"]
  end

  UI --> API --> CORE --> STORE
```

---

## 2. 关键架构设计决策

1. **双运行环境物理隔离**：
   - 主应用与核心工作流运行于锁定 `openjiuwen==0.1.19.post2` 的环境；
   - WorkSwarm 多智能体 `SwarmFlow` 运行于隔离解释器（`workswarm==0.2.7` / `openjiuwen==0.1.19`），通过 JSON-over-stdio 进程间通信并剥离外部网络访问（仅保留 Windows `asyncio` 环回自管道）。
2. **程序目录与用户数据目录严格分离**：
   - 程序安装目录只读运行，实机验收证实 `program_dir_zero_sqlite_writes: true`；
   - 全部 9 个 SQLite WAL 数据库落于独立 `LUNHENG_DATA_DIR`，卸载安装版后逐字节保留且重装无缝续接。
3. **无编译安全文档解析**：
   - LaTeX 源稿采用静态语法/宏解析（绝不调用 `\write18` 或外部 TeX 编译），DOCX/SVG 显式禁用 DTD/XXE 与恶意脚本标签，PNG/JPEG 拦截 100MP 解压炸弹。
4. **全协议一致性**：
   - CLI、HTTP API、FastMCP 与 Native stdio MCP 共享同一确定性内核，避免不同入口输出互相矛盾的核查结论。
