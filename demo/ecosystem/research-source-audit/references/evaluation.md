# 真实源稿评测口径

协议 `real-source-audit-v2` 使用 4 个开发工程与 4 个冻结工程，全部有明确 CC BY 4.0 或 CC BY-SA 4.0 许可。每篇保存真实原版、含合成 AuditProbe 的缺陷版和修复版。

指标包括导入成功率、预期位置覆盖率、目标探针检出率、原定位命中率、修复关闭率、重复执行一致率、原版已确认工单数、网络阻断次数与模型调用数。输出拒绝覆盖；冻结记录绑定清单、归档、解析器、规则与评分源码哈希；历史执行按文件哈希链接。

原版的已确认工单必须逐条人工复核。当前 CASIMIR 一例把 large/small 两个测试集合并为 test，工程复核认为疑似规则误报，不是原论文科学错误。不得为改善已读冻结结果而现场调参。

复现命令从 `demo` 目录执行：

```bash
python tools/evaluate_real_sources.py --cohort dev --freeze-only --freeze evidence/real_sources/dev_v2_freeze.json
python tools/evaluate_real_sources.py --cohort dev --freeze evidence/real_sources/dev_v2_freeze.json --output evidence/real_sources/dev_v2_repeat.json
python tools/evaluate_real_sources.py --cohort holdout --freeze-only --freeze evidence/real_sources/holdout_v2_freeze.json
python tools/evaluate_real_sources.py --cohort holdout --freeze evidence/real_sources/holdout_v2_freeze.json --output evidence/real_sources/holdout_v2_repeat.json
```

这些命令会校验既有冻结；输出须为不存在的新路径。若需新测量，选择新输出并保留旧结果及 superseded 历史。
