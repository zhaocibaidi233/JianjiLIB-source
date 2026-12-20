# -*- coding: utf-8 -*-
"""B2a 后端导入流水线定向回归（P0）。

覆盖本轮修复的关键口径：
  - 同批重复 905 条码去重，卷册号与条码一一对位；
  - 异书撞号判定（混入一条同种复本也不能放行异书）；
  - 脏入库日期显式报错；
  - 导出编码白名单 / 映射 tag$code 边界校验；
  - 任务回收尊重租约（心跳新鲜的 running 不被误杀）；
  - 批量导入暂存抬号、提交前统一执行；
  - 预览解析缓存有界往返；
  - 旧版 905 布局映射读取时幂等兼容。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.marc import Field, Record, Subfield


# ---------------------------------------------------------------------------
# 卷册号 / 条码去重
# ---------------------------------------------------------------------------

def _record_with_duplicate_905() -> Record:
    return Record(
        leader=" " * 24,
        fields=[
            Field("905", subfields=[Subfield("b", "BC001"), Subfield("v", "上册")]),
            # 重复条码：旧实现卷册号不去重，会再占一个册位并把"下册"错标成"上册"
            Field("905", subfields=[Subfield("b", "BC001"), Subfield("v", "下册")]),
            Field("905", subfields=[Subfield("b", "BC002"), Subfield("v", "下册")]),
        ],
    )


def test_barcodes_dedupe_duplicate_905():
    from app.services.batch import _record_barcodes

    assert _record_barcodes(_record_with_duplicate_905()) == ["BC001", "BC002"]


def test_copy_volumes_dedupe_and_align_with_barcodes():
    from app.services.batch import _record_copy_volumes

    volumes = _record_copy_volumes(_record_with_duplicate_905())
    assert volumes == ["上册", "下册"]


# ---------------------------------------------------------------------------
# 异书撞号判定
# ---------------------------------------------------------------------------

def _make_existing(db, *, call_no: str, isbn_norm: str, title_norm: str):
    from app.models import BookLibrary, HoldingORM, RecordORM

    lib = BookLibrary(name="撞号测试库")
    db.add(lib)
    db.flush()
    rec = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24,
                     fields=[{"tag": "200", "sf": [["a", title_norm]]}],
                     source="test", title_norm=title_norm, isbn_norm=isbn_norm)
    db.add(rec)
    db.flush()
    db.add(HoldingORM(record_id=rec.id, library_id=lib.id, barcode=f"BC{rec.id:06d}",
                     accession_no=f"BC{rec.id:06d}", call_no=call_no, status="AVAILABLE"))
    db.flush()
    return lib, rec


def test_set_book_no_rejects_other_book_conflict(db):
    from app.models import RecordORM
    from app.services.batch import set_book_no

    lib, _ = _make_existing(db, call_no="I247/2", isbn_norm="ISBN-OLD", title_norm="旧书")
    other = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24, fields=[],
                      source="test", title_norm="新书", isbn_norm="ISBN-NEW")
    db.add(other)
    db.flush()

    with pytest.raises(ValueError, match="已被本库其它记录占用"):
        set_book_no(db, other, "I247", "2")


def test_set_book_no_allows_same_copy(db):
    from app.models import RecordORM
    from app.services.batch import set_book_no

    lib, _ = _make_existing(db, call_no="I247/2", isbn_norm="ISBN-SAME", title_norm="同种书")
    same = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24, fields=[],
                     source="test", title_norm="同种书", isbn_norm="ISBN-SAME")
    db.add(same)
    db.flush()

    # 同 ISBN / 同题名的复本不算冲突，不应抛错
    assert set_book_no(db, same, "I247", "2") == "I247/2"


# ---------------------------------------------------------------------------
# 入库日期解析
# ---------------------------------------------------------------------------

def test_parse_acquired_at_valid_and_empty():
    from app.services.delivery_import import _parse_acquired_at

    assert _parse_acquired_at("") is None
    assert _parse_acquired_at(None) is None
    dt = _parse_acquired_at("2026/9/20 17:41:26")
    assert dt is not None and dt.year == 2026 and dt.month == 9 and dt.day == 20


def test_parse_acquired_at_dirty_value_raises():
    from app.services.delivery_import import _parse_acquired_at

    with pytest.raises(ValueError, match="入库日期无法解析"):
        _parse_acquired_at("not-a-date")


# ---------------------------------------------------------------------------
# 边界校验
# ---------------------------------------------------------------------------

def test_encoding_whitelist_rejects_unknown():
    from fastapi import HTTPException

    from app.api.import_export import _encoding_or_400

    assert _encoding_or_400("GBK") == "gbk"
    assert _encoding_or_400("utf-8") == "utf-8"
    with pytest.raises(HTTPException) as exc:
        _encoding_or_400("evil; DROP TABLE")
    assert exc.value.status_code == 400


def test_field_mapping_validates_tag_code():
    from fastapi import HTTPException

    from app.api.import_export import _field_mapping_or_400

    good = _field_mapping_or_400('{"909$a": "905$b"}')
    assert good == {"909$a": "905$b"}

    with pytest.raises(HTTPException) as exc:
        _field_mapping_or_400('{"bad": "905$b"}')
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        _field_mapping_or_400('{"909$a": "nope"}')
    assert exc.value.status_code == 400


# ---------------------------------------------------------------------------
# 任务回收尊重租约
# ---------------------------------------------------------------------------

def test_recover_interrupted_jobs_respects_lease(db):
    from app.models import Job
    from app.services.batch import recover_interrupted_jobs

    now = datetime.now(timezone.utc)
    fresh = Job(type="import-iso", status="running", locked_at=now)
    expired = Job(type="import-iso", status="running", locked_at=now - timedelta(minutes=10))
    cancelling_fresh = Job(type="batch-cataloging", status="cancelling", locked_at=now)
    pending = Job(type="import-iso", status="pending")
    db.add_all([fresh, expired, cancelling_fresh, pending])
    db.flush()

    n = recover_interrupted_jobs(db, lease_timeout=300)
    db.refresh(fresh)
    db.refresh(expired)
    db.refresh(cancelling_fresh)
    db.refresh(pending)

    assert n == 2  # 过期 running + pending
    assert fresh.status == "running"                      # 心跳新鲜，不被误杀
    assert cancelling_fresh.status == "cancelling"      # 心跳新鲜，留给当前 worker
    assert expired.status == "error"
    assert pending.status == "error"


# ---------------------------------------------------------------------------
# 批量导入暂存抬号
# ---------------------------------------------------------------------------

def test_pending_raise_staged_then_flushed(db):
    from app.models import CallNoCounter
    from app.services.batch import _flush_pending_raises, _stage_raise_seq

    key = "lib1|I247"
    _stage_raise_seq(db, key, 9)
    _stage_raise_seq(db, key, 12)  # 同键取最大目标
    _flush_pending_raises(db)

    row = db.get(CallNoCounter, key)
    assert row is not None and row.current_seq == 12


# ---------------------------------------------------------------------------
# 预览解析缓存
# ---------------------------------------------------------------------------

def test_preview_cache_roundtrip(db):
    from app.api import import_export as ie
    from app.models import PreviewCache

    rec = Record(leader=" " * 24, fields=[
        Field("200", subfields=[Subfield("a", "缓存往返测试")]),
        Field("690", subfields=[Subfield("a", "I247.5")]),
    ])
    key = ie._preview_cache_key(b"FAKEISO", "tester")
    ie._preview_cache_store(db, key, [rec], [], operator="tester")
    assert db.get(PreviewCache, key) is not None

    loaded = ie._preview_cache_load(db, key)
    assert loaded is not None
    records, parse_errors = loaded
    assert len(records) == 1
    assert records[0].first_value("200", "a") == "缓存往返测试"
    assert parse_errors == []

    # 不同操作人不串缓存
    other = ie._preview_cache_load(db, ie._preview_cache_key(b"FAKEISO", "someone-else"))
    assert other is None
    db.query(PreviewCache).filter(PreviewCache.key == key).delete()
    db.commit()


def test_preview_cache_stored_in_database_not_local_dir(db, monkeypatch):
    """缓存落在数据库表（跨进程/多实例共享），不再写进程本地磁盘目录。"""
    from app.api import import_export as ie
    from app.models import PreviewCache

    rec = Record(leader=" " * 24, fields=[
        Field("200", subfields=[Subfield("a", "数据库缓存测试")]),
    ])
    key = ie._preview_cache_key(b"DB-CACHE", "tester")
    ie._preview_cache_store(db, key, [rec], ["warn"], operator="tester")
    row = db.get(PreviewCache, key)
    assert row is not None and row.operator == "tester" and row.byte_size > 0
    assert not hasattr(ie, "_PREVIEW_CACHE_DIR")      # 不再依赖本机目录
    # 新会话（等同另一个实例）也能读到同一份缓存
    from app.db import SessionLocal
    s2 = SessionLocal()
    try:
        got = ie._preview_cache_load(s2, key)
        assert got is not None and got[0][0].first_value("200", "a") == "数据库缓存测试"
    finally:
        s2.close()
        db.rollback()
    db.query(PreviewCache).filter(PreviewCache.key == key).delete()
    db.commit()


def test_preview_cache_eviction_respects_limits(db, monkeypatch):
    """超出条数/体积上限时按最旧 accessed_at 淘汰；新写入的条目保留。"""
    from app.api import import_export as ie
    from app.models import PreviewCache

    monkeypatch.setattr(ie, "_PREVIEW_CACHE_MAX_ENTRIES", 2)
    monkeypatch.setattr(ie, "_preview_cache_max_bytes", lambda: 10 * 1024 * 1024)
    db.query(PreviewCache).delete()
    db.commit()
    rec = Record(leader=" " * 24, fields=[Field("200", subfields=[Subfield("a", "x")])])
    keys = [ie._preview_cache_key(f"EVICT-{i}".encode(), "op") for i in range(3)]
    for k in keys:
        ie._preview_cache_store(db, k, [rec], [], operator="op")
    left = {row[0] for row in db.query(PreviewCache.key).all()}
    assert len(left) == 2 and keys[-1] in left and keys[0] not in left
    db.query(PreviewCache).delete()
    db.commit()


# ---------------------------------------------------------------------------
# 旧版 905 布局映射兼容
# ---------------------------------------------------------------------------

def test_legacy_905_mapping_translated():
    from app.services.settings import _normalize_export_mapping

    # 出现旧字段 905$h → 整份按旧布局翻译：$h 条码→$b，$b 索书号→$s
    legacy = _normalize_export_mapping({"905$h": ["905$b"], "905$b": ["905$s"]})
    assert legacy == {"905$b": ["905$s"]}

    # 新布局（无 $h）保持原样，不把 $b（条码）误译成 $s
    modern = _normalize_export_mapping({"905$b": ["909$a"]})
    assert modern == {"905$b": ["909$a"]}


# ---------------------------------------------------------------------------
# 发货清单分组键
# ---------------------------------------------------------------------------

def test_group_key_groups_same_book():
    from app.services.delivery_import import _group_key

    base = dict(isbn="9787020002209", title="同一本书", subtitle="", part_no="",
                part_name="", parallel_title="", series="", series_part="", series_vol="",
                authors=[], role="", other_author="", publisher="", place="", year="",
                edition="", binding="", language="", pages="", chart="", size="",
                attach="", abstract="", note="", price="", author_mark="",
                four_corner="", call_no="", location="",
                shelf_no="", volume="", qty=1)
    row_a = SimpleNamespace(**base)
    row_b = SimpleNamespace(**{**base, "shelf_no": "A-01"})  # 排架号不进分组键
    extras = {"class_no": "I247", "book_no": "1", "volume": ""}

    assert _group_key(row_a, extras) == _group_key(row_b, extras)

    row_c = SimpleNamespace(**{**base, "title": "另一本书"})
    assert _group_key(row_a, extras) != _group_key(row_c, extras)
