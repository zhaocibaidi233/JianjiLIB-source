# -*- coding: utf-8 -*-
"""BE-02 ③ 并发口径：取号不重号、借还不超借、列表与按筛选删除口径一致。

这些是线上最容易"静默出错"的三类并发：号发重、同一册被两个人借走、列表看到的
和删掉的不是同一批。`records.py::_record_query` 是列表与按筛选删除共用的唯一
真源（刻意设计，不在测试里改动），这里只验证它的口径在并发/筛选下保持一致。
"""
from __future__ import annotations

import threading

from app.api.records import _record_query
from app.db import SessionLocal
from app.models import HoldingORM, LoanORM, ReaderORM
from app.services import circulation
from app.services.batch import bump_counter
from conftest import make_library, make_reader, make_record


def test_concurrent_counter_no_duplicate():
    """多线程并发取同一号段：返回序号互不重复。"""
    threads = 12
    barrier = threading.Barrier(threads)
    results: list[int] = []
    lock = threading.Lock()

    def worker():
        session = SessionLocal()
        try:
            barrier.wait()
            seq = bump_counter(session, "lib1|I247")
            session.commit()
            with lock:
                results.append(seq)
        finally:
            session.close()

    workers = [threading.Thread(target=worker) for _ in range(threads)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()

    assert len(results) == threads
    assert len(set(results)) == threads, f"出现重号：{[s for s in results if results.count(s) > 1]}"


def test_concurrent_borrow_no_over_loan(db):
    """同一册被多线程同时借：只有一条 ACTIVE 借阅，不超借。"""
    lib = make_library(db, "并发借阅库")
    _, holding = make_record(db, lib.id, barcode="BK000001")
    reader = make_reader(db, lib.id, card_no="RR0001")
    db.commit()

    rules = circulation.normalize_rules(None)
    threads = 8
    barrier = threading.Barrier(threads)
    outcomes: list[str] = []
    outcomes_lock = threading.Lock()

    def worker():
        session = SessionLocal()
        try:
            barrier.wait()
            r = session.get(ReaderORM, reader.id)
            h = session.get(HoldingORM, holding.id)
            circulation.borrow(session, reader=r, holding=h, title="测试书目",
                               rules=rules, operator="test")
            session.commit()
            status = "ok"
        except ValueError:
            session.rollback()
            status = "rejected"
        finally:
            session.close()
        with outcomes_lock:
            outcomes.append(status)

    workers = [threading.Thread(target=worker) for _ in range(threads)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()

    assert outcomes.count("ok") == 1, f"应只借出 1 册，实际 outcomes={outcomes}"
    active = (db.query(LoanORM)
              .filter(LoanORM.holding_id == holding.id,
                      LoanORM.status == "ACTIVE").count())
    assert active == 1, "该册存在多条 ACTIVE 借阅（超借）"


def test_list_and_filter_delete_same_scope(db):
    """列表查询与按筛选删除走同一 `_record_query`：命中数 = 实际删除数。"""
    lib = make_library(db, "筛选口径库")
    for i in range(5):
        make_record(db, lib.id, title=f"甲{i}", source="A", barcode=f"AA{i:05d}")
    for i in range(3):
        make_record(db, lib.id, title=f"乙{i}", source="B", barcode=f"BB{i:05d}")
    db.commit()

    query = _record_query(db, library_id=lib.id, source="A")
    matched = query.count()
    rows = query.all()
    matched_ids = {r.id for r in rows}
    assert matched == 5 and len(matched_ids) == 5

    # 复刻 batch-delete 的筛选分支：锁行 → 删行 → 提交。
    from app.services.circulation import lock_record
    for rid in sorted(matched_ids):
        lock_record(db, rid)
    for orm in rows:
        db.delete(orm)
    db.commit()

    remaining_a = _record_query(db, library_id=lib.id, source="A").count()
    remaining_b = _record_query(db, library_id=lib.id, source="B").count()
    assert remaining_a == 0
    assert remaining_b == 3


def test_filter_consistency_across_conditions(db):
    """多条件叠加时，count 与实际行集合一致（不出现 count 对不上列表）。"""
    lib = make_library(db, "多条件库")
    for i in range(4):
        make_record(db, lib.id, title=f"重复题名{i}", source="C",
                    barcode=f"CC{i:05d}")
    make_record(db, lib.id, title="另一种书", source="D", barcode="DD00001")
    db.commit()

    query = _record_query(db, library_id=lib.id, title="重复题名")
    assert query.count() == 4
    assert {r.title_norm for r in query.all()} == {f"重复题名{i}" for i in range(4)}
