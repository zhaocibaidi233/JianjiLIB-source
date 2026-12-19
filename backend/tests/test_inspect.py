# -*- coding: utf-8 -*-
"""PRD-05 数据质量体检：索书号冲突、条码断号、重复书目检测口径校验。"""
from __future__ import annotations

from app.api.inspect import (_q_dup_callno_diff_book, _q_no_barcode,
                             barcode_gaps)
from app.api.records import dedup
from app.models import HoldingORM, RecordORM
from conftest import make_library, make_record


def _seed(db):
    lib = make_library(db, "体检测试库")
    # A / C 同一本书（同 ISBN 同题名），占用同一索书号——不算冲突
    rec_a, _ = make_record(db, lib.id, title="哈利波特", barcode="0001",
                           class_no="I287.8", author="罗琳")
    rec_c, _ = make_record(db, lib.id, title="哈利波特", barcode="0005",
                            class_no="I287.8", author="罗琳")
    rec_a.isbn_norm = "9787020000011"
    rec_c.isbn_norm = "9787020000011"
    # B 另一本书却占用了 A/C 的同一索书号——异书同号冲突
    rec_b, _ = make_record(db, lib.id, title="小王子", barcode="0002",
                           class_no="I287.8", author="圣埃克苏佩里")
    rec_b.isbn_norm = "9787020000028"
    # D 没有条码的馆藏
    d = RecordORM(library_id=lib.id, marc_raw=b"", leader=" " * 24,
                  fields=[{"tag": "200", "sf": [["a", "无题"]]}], source="test",
                  title_norm="无题", class_no="I287.8")
    db.add(d)
    db.flush()
    db.add(HoldingORM(record_id=d.id, library_id=lib.id, barcode=None,
                      accession_no=None, call_no="I287.8/1", status="AVAILABLE"))
    db.commit()
    return lib


def test_no_barcode_only_flags_records_without_barcode(db):
    lib = _seed(db)
    flagged = {r.id for r in _q_no_barcode(db, lib.id).all()}
    records = db.query(RecordORM).filter(RecordORM.library_id == lib.id).all()
    assert len(flagged) == 1
    assert next(r for r in records if r.id in flagged).title_norm == "无题"


def test_barcode_gaps_detect_missing_sequence(db):
    lib = _seed(db)
    gaps = barcode_gaps(library_id=lib.id, db=db)
    assert gaps["segment_count"] == 1
    seg = gaps["items"][0]
    assert seg["prefix"] == ""
    assert seg["from"] == 3 and seg["to"] == 4
    assert seg["count"] == 2


def test_dup_callno_excludes_same_book(db):
    """同 ISBN 同题名、占用同一索书号：复本不算冲突，体检结果为空。"""
    lib = make_library(db, "同书库")
    rec_a, _ = make_record(db, lib.id, title="哈利波特", barcode="0001",
                           class_no="I287.8", author="罗琳")
    rec_c, _ = make_record(db, lib.id, title="哈利波特", barcode="0002",
                           class_no="I287.8", author="罗琳")
    rec_a.isbn_norm = "9787020000011"
    rec_c.isbn_norm = "9787020000011"
    db.commit()
    flagged = {r.id for r in _q_dup_callno_diff_book(db, lib.id).all()}
    assert flagged == set()


def test_dup_callno_flags_diff_book(db):
    """不同书占用同一索书号：冲突两端都报。"""
    lib = _seed(db)
    flagged = {r.id for r in _q_dup_callno_diff_book(db, lib.id).all()}
    records = {r.title_norm: r.id for r in
               db.query(RecordORM).filter(RecordORM.library_id == lib.id).all()}
    assert records["小王子"] in flagged
    # 无题记录缺题名/ISBN，与他人同号同样报出
    assert records["无题"] in flagged


def test_dedup_by_isbn(db):
    lib = _seed(db)
    hits = dedup(isbn="9787020000011", library_id=lib.id, db=db)
    assert hits["count"] == 2
    assert {h["title"] for h in hits["duplicates"]} == {"哈利波特"}
