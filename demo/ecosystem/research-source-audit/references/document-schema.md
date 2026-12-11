# 输入与来源定位

最小稿件 JSON 含 `manuscript` 和 `experiment`。`manuscript.paragraphs` 每项至少有唯一 `id` 和 `text`；实验逐行记录位于 `experiment.test_rows`，二分类标签为 0/1。完整校验以 `prototype/engine.py::validate_input` 和 MCP 注册时的 JSON Schema 为准。

多文件 ZIP 导入后，段落 `locator` 可包含：

- `source_path`：工程内 POSIX 相对路径。
- `source_sha256`：该来源文件的 SHA-256。
- `line_start` / `line_end`：1-based 来源行范围。
- `source_excerpt`：用于校验和唯一定位的派生来源片段。

表格的 `table.cells` 保存渲染文本字符区间；`table.source_cells` 与网格对齐，保存每个单元格的来源。规则锚点把对应信息展开为 `source_path`、`source_sha256`、`source_line_start`、`source_line_end`。旧单文件和旧审计不增加这些字段。

ZIP 在内存中读取。绝对路径、包外引用、重复/大小写冲突、链接、加密、控制字符、非 UTF-8、循环引用、异常压缩比和超限输入会失败；不会把失败结果写成完整核查。
