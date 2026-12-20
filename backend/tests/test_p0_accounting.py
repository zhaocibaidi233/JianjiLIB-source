# -*- coding: utf-8 -*-
"""B4 P0 账目 / 审计 / 体检口径测试。

- outbox：`copies=0` 不得被兜底改写成 1；
- 清日志：删完必须留一条哨兵行，不能无痕抹除；
- 达标评估：年初馆藏近似要减去年内新增；
- 登录账：总种数按 distinct 记录计，不把各批次种数直接相加；
- 记录历史：书目删除后，该记录的变更历史仍可查。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select

from app.core import oplog
from app.db import SessionLocal
from app.models import (RecordLog, RecordORM, HoldingORM,
                        STATUS_AVAILABLE, STATUS_LOST, STATUS_WITHDRAWN)
from app.services import assessment as assessment_svc
from app.services import record_logs
from app.services import oplog_outbox as outbox_svc
from conftest import make_library, make_record


def _business_session():
    db = SessionLocal()
    db.info["oplog_business"] = True
    return db


def test_outbox_preserves_zero_copies(db):
    lib = make_library(db, "零册测试库")
    db.commit()
    session = _business_session()
    try:
        oplog.begin()
        oplog.set_meta(request_id="req-zero", method="POST", path="/api/records",
                       operator="张三", module="records")
        oplog.append_bulk("import", library_id=lib.id, count=0,
                           note="零册汇总行")
        session.commit()
        outbox_svc.process_outbox(session)
        logs = session.execute(select(RecordLog)).scalars().all()
        assert len(logs) == 1
        assert logs[0].copies == 0
    finally:
        oplog.discard()
        session.close()


def test_clear_logs_leaves_sentinel(db):
    lib = make_library(db, "清日志库")
    for i in range(3):
        db.add(RecordLog(action="update", library_id=lib.id, record_id=i + 1,
                         title=f"书{i+1}", barcode=f"CL{i+1:04d}", copies=1,
                         note="旧日志"))
    db.flush()
    deleted = record_logs.clear_logs(db, operator="admin")
    assert deleted == 3
    remaining = db.execute(select(RecordLog)).scalars().all()
    assert len(remaining) == 1
    sentinel = remaining[0]
    assert sentinel.action == "settings"
    assert "清除" in (sentinel.note or "") and "admin" in (sentinel.note or "")
    assert sentinel.copies == 0


def test_assessment_stock_begin_subtracts_new_copies(db):
    lib = make_library(db, "评估口径库")
    now = datetime.now(timezone.utc)
    # 一条去年入藏的在架册（不计本年新增）
    _, old_h = make_record(db, lib.id, title="旧书", barcode="AS00001")
    old_h.acquired_at = now.replace(year=now.year - 1)
    # 一条本年入藏的在架册（计入 new_copies_year）
    _, new_h = make_record(db, lib.id, title="新书", barcode="AS00002")
    new_h.acquired_at = now
    # 一条本年剔旧、一条本年遗失（入藏也在本年，同样计入本年新增）
    _, w = make_record(db, lib.id, title="剔旧书", barcode="AS00003")
    w.status = STATUS_WITHDRAWN
    w.withdrawn_at = now
    _, l = make_record(db, lib.id, title="遗失书", barcode="AS00004")
    l.status = STATUS_LOST
    l.withdrawn_at = now
    db.flush()

    data = assessment_svc.build_assessment(db, year=now.year, library_id=lib.id)
    c = data["counts"]
    # 年初 ≈ 在架 + 剔旧 + 遗失 − 本年新增（年内入藏的册不在年初存量里）
    assert c["stock_begin_approx"] == c["stock_copies"] + c["withdrawn_year"] \
        + c["lost_year"] - c["new_copies_year"]
    assert c["stock_copies"] == 2 and c["new_copies_year"] == 3
    assert c["withdrawn_year"] == 1 and c["lost_year"] == 1
    assert c["stock_begin_approx"] == 1


def test_accession_summary_titles_distinct_across_batches(db):
    from app.api.accession import accession_summary
    lib = make_library(db, "登录账库")
    record, h1 = make_record(db, lib.id, title="跨批次同一种", barcode="AC00001")
    h2 = HoldingORM(record_id=record.id, library_id=lib.id, barcode="AC00002",
                    accession_no="AC00002", accession_batch_no="B2",
                    acquired_at=datetime.now(timezone.utc),
                    call_no="I247/2", status=STATUS_AVAILABLE)
    h1.accession_batch_no = "B1"
    h1.acquired_at = datetime.now(timezone.utc)
    db.add(h2)
    db.flush()

    summary = accession_summary(library_id=lib.id, db=db)
    assert summary["summary"]["copies"] == 2
    # 同一种两册分属两批：总种数是 1，不是 2
    assert summary["summary"]["titles"] == 1
    assert len(summary["batches"]) == 2


def test_record_history_readable_after_record_deleted(db):
    lib = make_library(db, "历史留痕库")
    record, _ = make_record(db, lib.id, title="将被删除的书", barcode="HL00001")
    rid = record.id
    db.add(RecordLog(action="create", library_id=lib.id, record_id=rid,
                     title="将被删除的书", barcode="HL00001", copies=1,
                     note="建档"))
    db.flush()

    db.execute(delete(RecordORM).where(RecordORM.id == rid))
    db.flush()

    items, total = record_logs.list_logs(db, limit=50, record_id=rid)
    assert total == 1 and items[0]["record_id"] == rid
