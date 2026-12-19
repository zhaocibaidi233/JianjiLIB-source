# -*- coding: utf-8 -*-
"""BE-07 导入内存基准：构造合成 ISO 数据，用 tracemalloc 测解析峰值。

## 用法

```
backend/.venv/Scripts/python.exe -m tests.bench_import_memory [记录条数]
```

输出文件大小、解析峰值（MB）、每条记录占用（KB）。CI / 本机 pytest 里跑的是
`test_import_streaming.py` 里的小样本断言；本脚本用于现场放大样本复核内存水位。

## 口径说明

- tracemalloc 只统计 Python 层分配；psycopg2 / openpyxl 等 C 层缓冲另计，实测峰值
  以进程 RSS 为准，本脚本数字是**下限**参考；
- 批量写库已按 500 条一提交（见 `services.batch.import_records_to_db`），解析侧
  记录列表随批次释放；续导偏移见 `run_iso_import_job(resume_from=...)`。
"""
from __future__ import annotations

import os
import tracemalloc

from app.core.marc import Field, Record, Subfield, record_to_iso
from app.io.iso import read_iso


def _synthetic_record(index: int) -> Record:
    rec = Record()
    f200 = Field("200", "1", " ")
    f200.subfields = [Subfield("a", f"测试书目{index}"), Subfield("f", "测试作者")]
    f690 = Field("690", " ", " ")
    f690.subfields = [Subfield("a", "I247")]
    f905 = Field("905", " ", " ")
    f905.subfields = [Subfield("b", f"BC{index:08d}"), Subfield("s", "I247/1")]
    rec.fields.extend([f200, f690, f905])
    return rec


def build_iso_bytes(count: int) -> bytes:
    return b"".join(
        record_to_iso(_synthetic_record(i), encoding="gb18030")
        for i in range(count))


def run_benchmark(count: int) -> dict:
    data = build_iso_bytes(count)
    tracemalloc.start()
    try:
        records, errors = read_iso(data)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {
        "records": len(records),
        "errors": len(errors),
        "file_bytes": len(data),
        "peak_bytes": peak,
        "peak_mb": peak / 1024 / 1024,
        "kb_per_record": (peak / 1024) / max(count, 1),
    }


def main() -> None:
    count = int(os.environ.get("BENCH_RECORDS", "2000") if len(os.sys.argv) < 2
                else os.sys.argv[1])
    result = run_benchmark(count)
    print(f"记录条数: {result['records']}（错误 {result['errors']}）")
    print(f"文件大小: {result['file_bytes'] / 1024 / 1024:.2f} MB")
    print(f"解析峰值: {result['peak_mb']:.2f} MB（{result['kb_per_record']:.1f} KB/条）")


if __name__ == "__main__":
    main()


# 供 pytest 直接调用的小样本夹具/函数。
def parse_sample(count: int = 500) -> tuple[list, int, int]:
    data = build_iso_bytes(count)
    tracemalloc.start()
    try:
        records, errors = read_iso(data)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return records, len(errors), peak
