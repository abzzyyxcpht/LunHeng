# 《论衡 LunHeng》V8.0 Round 3 — 已知限制、外部阻塞与诚实边界声明

本文件严格遵循科学诚信与工程透明度原则，如实披露 V8.0 Round 3 当前的全部能力边界、外部环境阻塞项与尚未开展事项，绝不以离线测试或本地打包结果冒充外部已验证状态。

---

## 一、外部环境与平台阻塞项（均诚实标注，零伪造）

1. **在线多厂商大模型实时对比评测（External Blocked）**：
   - 本机已配置的 MiniMax 实测返回 **HTTP 402（余额不足）**，其余云端厂商（ModelArts / DeepSeek / Qwen / OpenAI / Anthropic）尚未配置可用生产密钥。
   - 因此，本轮所有 Benchmark V3、12 幕演示与稳定性回归均严格运行于 **`offline_deterministic`** 模式（`llm_calls=0`, `actual_tokens=null`, `actual_cost_usd=null`）；模型 HTTP 402 降级路径已通过真实容灾测试验证，绝不伪造任何线上模型调用、Token 或费用账单。
2. **openJiuwen Agentic Hub 7 套生态资产线上上架（`Pending Manual Upload`）**：
   - `release/V8-Round3/ecosystem_hub_packages/` 下全部 7 个资产 ZIP 包（6 套 v2.0.0 + 1 套新增 V8 `scientific-quality-v2-skill.zip` v1.0.0）已 100% 通过洁净沙盒自检、CRC 与 0 密钥扫描，但平台上传需参赛团队人工登录账号与确认协议，当前状态严格标为 **`Pending Manual Upload`**。
3. **上游 `openJiuwen-ai/agent-core` PR #3731 与 PR #3729（`Pending Manual CLA Signature & Maintainer Review`）**：
   - 2026-12-17 只读核查显示两个 PR 均为 `open`（`merged=False`），且 CLA Assistant 最新标记仍为 `not_signed`。因 CLA 涉及个人法律承诺，系统严禁代签，需作者本人登录 CLA Assistant 完成签署并点击 Recheck。
4. **真实外部科研人员用户研究（`Pending User Study`）**：
   - 本轮 UX 审计、22 项 Playwright 真实浏览器验收与 5 视口零溢出测试均由自动化测试与工程视觉审校完成，**尚未开展外部真实科研人员双盲可用性实验**，明确标为 `Pending User Study`，绝不编造用户满意度评分或访谈语录。

---

## 二、真实引擎算法短板（已在 `V8_ROUND3_ERROR_ANALYSIS.md` 全量公开）

1. **Benchmark V3 真实开源论文误报（1/14）**：未修改的真实 SciFact PDF（`V8-WF-02`）因 `pypdf` 整页合段触发 1 例 `correlation_to_causation` 假阳性（同论文 LaTeX 版为 0 误报）；真实开源论文总体 `FPR=0.3333`（样本量 n=3 未改真论文）。
2. **12 项实测已知算法边界（`EA-01`–`EA-12`）**：包括单一数据集示例词触发 `meta_analysis` 误判（`EA-01`）、科学计数法 `p=10^-3` 截断（`EA-04`）、中英文否定词盲视（`EA-05`）、`"baseline"` 跨学科串扰（`EA-06`）、CONSORT 句子中 95% CI 与后置 Cohen's d 错配（`EA-09`）、`[0, 1]` 比例轴与 `%` 量纲未归一（`EA-10`）、p 值阈值二分法误判（`EA-11`）、PDF Unicode 连字 `ﬁ` 导致合法 ASCII 引文被拒（`EA-12`）等。全部 12 项均已形成明确修复设计与回归 ID，留待后续补丁版本在保持跨版本兼容前提下统一收敛。
3. **非原始数据验证边界**：离线审稿阶段系统无法访问作者原始实验数据表或生物样本原始记录，因此所有 10 要素判断面板均强制标注 `raw_data_verified=false`，明确区分「A 类可直接数学复算」「B 类上下文方法疑点」与「C 类须由领域专家/作者人工裁决」。

---

## 三、发行形态与部署边界说明

1. **Windows 桌面安装包与便携版**：为严格遵守「V7.0.0 正式发行物绝对不可变」原则，本轮 **未覆盖** 根目录 V7 正式产物（`论衡.exe`、`论衡安装程序.exe`、`论衡-Windows-x64-免安装.zip`、`LunHeng-Portable/`）。作为替代验证，本轮在**严格只读**模式下直接借用 `LunHeng-Portable/runtime/python.exe`（无 PIL/numpy/matplotlib/fastmcp/playwright）完成 V8 Round 3 全量核心链路 **5/5 兼容性实测**（含纯标准库便携图表分析 `25.83 ms`）；如需为 V8 Round 3 单独打包独立 Windows EXE / NSIS 安装程序，可在正式封版时指向新输出目录独立构建。
2. **首次懒加载冷启动尖峰**：性能基准实测中 `expert_routing` 第 1 次请求因懒加载 `expert_collaboration_v2` / `openjiuwen` 模块出现 `2066.43 ms` 单次尖峰（热态 `P50=1.44 ms`、`P95=26.58 ms`），如对首击延迟有极致要求，可在服务启动后台预热该模块。
3. **测试集非开放世界承诺**：Benchmark V3（26 例）与历史基准的成绩仅对所声明数据集和离线确定性管线有效，不得直接外推为开放世界所有学科论文的通用准确率。
