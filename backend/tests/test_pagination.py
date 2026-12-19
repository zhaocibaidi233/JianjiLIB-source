# -*- coding: utf-8 -*-
"""BE-08 主列表 keyset 游标分页：口径正确 + 深翻页耗时不随页码增长。"""
from __future__ import annotations

import time

import pytest

from app.api.records import _record_query
from app.models import RecordORM
from app.services.paging import decode_cursor, encode_cursor, keyset_page, paginate
from conftest import make_library, make_record


def _seed(db, count: int = 120):
    lib = make_library(db, "游标分页库")
    for i in range(count):
        make_record(db, lib.id, title=f"游标书目{i}", barcode=f"CC{i:08d}")
    db.commit()
    return lib


def test_keyset_walk_covers_all_without_overlap(db):
    """游标逐页走到底：条数齐全、不重不漏、主键升序。"""
    lib = _seed(db, 120)
    seen: list[int] = []
    cursor: str | None = None
    while True:
        query = _record_query(db, library_id=lib.id)
        rows, next_cursor = keyset_page(query, RecordORM.id,
                                        decode_cursor(cursor) if cursor else None, 25)
        seen.extend(r.id for r in rows)
        if next_cursor is None:
            break
        cursor = next_cursor

    assert len(seen) == 120
    assert len(set(seen)) == 120
    assert seen == sorted(seen)


def test_legacy_page_size_still_supported(db):
    """旧接口 page/page_size 继续可用：首屏条数与 total 一致。"""
    lib = _seed(db, 120)
    query = _record_query(db, library_id=lib.id)
    total, rows = paginate(query, 1, 25)
    assert total == 120
    assert len(rows) == 25


def test_invalid_cursor_rejected(db):
    """脏游标 → 400，不进 SQL。"""
    with pytest.raises(Exception) as exc:
        decode_cursor("@@@not-a-cursor")
    assert getattr(exc.value, "status_code", None) == 400


def test_deep_page_latency_flat_with_page_number(db):
    """深翻页耗时不随页码增长：首页与末页（约第 5 页）同量级。

    keyset 走 `id > after` 索引扫描，不做 OFFSET；这里实测首页与深页耗时，
    断言深页不超过首页的 3 倍（量级一致）。数字写入汇报。
    """
    lib = _seed(db, 300)

    def time_page(after: int | None) -> float:
        query = _record_query(db, library_id=lib.id)
        started = time.perf_counter()
        keyset_page(query, RecordORM.id, after, 25)
        return time.perf_counter() - started

    first = min(time_page(None) for _ in range(5))
    # 末页起点：第 275 条之后（对应约第 12 页）
    deep_after = decode_cursor(encode_cursor(275))
    deep = min(time_page(deep_after) for _ in range(5))

    print(f"\n首页 {first * 1000:.2f} ms；深页(after≈275) {deep * 1000:.2f} ms；"
          f"比值 {deep / first:.2f}")
    assert deep <= 3 * first, f"深翻页耗时随页码增长：{deep:.3f}s vs 首页 {first:.3f}s"
