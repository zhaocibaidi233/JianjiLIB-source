# 后端导入流式化与分批（BE-07）

## 现状口径

- **上传落盘**：后台任务（ISO 导入、批量套录）上传时按 1 MB 分片写盘到
  `JIANJI_JOB_DATA_DIR`（默认 `backend/.job-data`），不在前台内存留全量副本；
  任务执行体从文件读取，结束后清理文件。
- **按类型上限**：ISO 256 MB、xlsx 64 MB（`api/import_export.py::_UPLOAD_LIMITS`）。
  超限返回 **413** 并带类型与上限说明；半截文件立即删除。
- **xlsx 读取**：openpyxl `read_only=True` 逐行迭代（`io/excel.py::_load_rows`），
  行数硬上限 `MAX_SHEET_ROWS=100_000`，防解压炸弹。
- **分批提交**：书目导入每 500 条一提交，检查点回写任务进度（`services.batch`）。
- **断点续导**：`POST /jobs/import-iso` 接受可选参数 `resume_from`（整数，跳过前 N 条）；
  任务结果回写 `processed`（含续导偏移的累计条数）与 `resume_from`，下次续传据此定位。
  老客户端不传该参数时行为不变。

## 接口兼容

- 既有字段与响应结构不变；仅上限按类型生效，超限返回清晰 413。
- 预览类接口仍走小文件读取入口（`read_upload`），不做全量流式解析。

## 内存基准

脚本：`backend/tests/bench_import_memory.py`

```
backend/.venv/Scripts/python.exe -m tests.bench_import_memory [记录条数]
# 或 BENCH_RECORDS=2000 python -m tests.bench_import_memory
```

实测（本机 Windows，tracemalloc 仅统计 Python 层分配）：

| 样本 | 文件大小 | 解析峰值 | 单条占用 |
|---|---|---|---|
| 2000 条合成 ISO | 0.23 MB | 3.25 MB | 1.7 KB/条 |

pytest 断言见 `tests/test_import_streaming.py`：500 条样本峰值预算 120 MB。

### 已知缺口（风险）

解析侧当前仍把整批记录物化为列表（`read_iso` → `records`），写库已分批。
按 1.7 KB/条线性外推，256 MB ISO（约 200 万条量级）的解析峰值会超过 500 MB 预算；
彻底的逐条流式解析（生成器贯通解析→清洗→写库）是后续优化项，未在本次范围内完成。
现场如遇超大文件，建议按书商批次拆分导入。

## 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `JIANJI_JOB_DATA_DIR` | `backend/.job-data` | 任务上传文件落盘目录 |
| `BENCH_RECORDS` | 2000 | 基准脚本样本条数（命令行参数优先） |
