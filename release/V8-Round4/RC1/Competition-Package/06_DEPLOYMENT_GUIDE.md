# 06｜《论衡 LunHeng》部署与运行说明

详细完整运维指南见 [`../../V8_ROUND4_DEPLOYMENT_GUIDE.md`](file:///e:/machinedeeplearning/HUAWEI%E4%BA%91/openJiuwen%E6%99%BA%E8%83%BD%E4%BD%93%E5%88%9B%E6%96%B0%E5%A4%A7%E8%B5%9B/release/V8-Round4/V8_ROUND4_DEPLOYMENT_GUIDE.md)，此处提炼评委 1 分钟快速启动方式。

---

## 方式一：Windows 10/11 免安装便携版（评委推荐，无需安装与 API Key）

1. 获取 `release/V8-Round4/windows_release/论衡-V8-Round4-Windows-x64-免安装.zip`（`199.85 MB`，SHA-256 `cf02144d2bfda806c11bf8b1fb5591f901eeba71397183775586d7d86c0d37e3`）。
2. 解压至任意本地目录（已实机验证支持中文与空格路径）。
3. 双击 `论衡.exe`，自动打开桌面研究工作台（内置 CPython `3.13.9` + `openjiuwen 0.1.19.post2` + `SwarmFlow 0.1.19`，无需任何预装环境）。

## 方式二：Windows 10/11 用户级 NSIS 安装程序（免管理员权限）

1. 运行 `release/V8-Round4/windows_release/论衡-V8-Round4-安装程序.exe`（`180.02 MB`，SHA-256 `4ec7aabc767f98bb27fcae3907d8fe060035c6062681788d73a9e855f2c95972`）。
2. 默认安装至 `%LOCALAPPDATA%\Programs\LunHeng-V8`（独立注册表 `LunHeng.Desktop.V8`，与 V7 互不覆盖）。
3. 卸载时零程序残留，全部 9 个用户 SQLite WAL 数据库逐字节保留，重装后自动续接。

## 方式三：源码 / CLI / MCP（Windows / Linux / macOS）

```bash
cd demo
python -m prototype.server --host 127.0.0.1 --port 8765 --mode offline-rules
# 浏览器打开 http://127.0.0.1:8765/
```

常用 CLI 验证命令：
```bash
python -B -m prototype.cli v8-tasks --action list
python -B -m prototype.cli v8-model-eval --mode readiness
python -B -m prototype.cli v8-benchmark-v4
```

## 安全与体验提示
- 服务仅监听 `127.0.0.1`，不对外暴露；
- 开源包未采购商业 EV 签名，Windows 首次弹出 SmartScreen 提示时请先核验 SHA-256 后点击“更多信息 → 仍要运行”。
