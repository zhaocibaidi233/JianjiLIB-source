# -*- coding: utf-8 -*-
"""PRD-02 整班借阅：借出/归还/清单口径校验。"""
from __future__ import annotations

from datetime import date

import pytest

from app.api.class_loan import export_class_loan
from app.models import STATUS_WITHDRAWN
from app.services import class_loan as svc
from conftest import make_library, make_record


def _seed(db, n: int = 5):
    lib = make_library(db, "整班借阅测试库")
    holdings = []
    for i in range(n):
        _, h = make_record(db, lib.id, title=f"书目{i+1}",
                           class_no=f"I247.{i+1}")
        holdings.append(h)
    db.commit()
    return lib, holdings


def test_create_and_return_class_loan(db):
    lib, holdings = _seed(db, 5)
    barcodes = [h.barcode for h in holdings[:4]]

    order = svc.create_class_loan(
        db, library_id=lib.id, class_name="三年级1班", barcodes=barcodes,
        due_on=None, note="图书角", operator="tester")
    db.commit()

    assert order.item_count == 4
    assert order.returned_count == 0
    assert order.status == "ACTIVE"
    assert order.due_on >= date.today()
    items = svc.list_items(db, order.id)
    assert len(items) == 4
    assert all(i.status == "ACTIVE" for i in items)
    # 快照落题名/索书号
    assert items[0].title and items[0].call_no

    # 同一册不能再进第二张在借整班单
    with pytest.raises(ValueError, match="已被借出"):
        svc.create_class_loan(
            db, library_id=lib.id, class_name="二年级2班",
            barcodes=[holdings[0].barcode], due_on=None, note=None, operator=None)

    # 整班归还
    svc.return_order(db, order)
    db.commit()
    assert order.status == "RETURNED"
    assert order.returned_count == 4
    assert all(i.status == "RETURNED" for i in svc.list_items(db, order.id))


def test_partial_return_auto_close_order(db):
    lib, holdings = _seed(db, 3)
    order = svc.create_class_loan(
        db, library_id=lib.id, class_name="四年级3班",
        barcodes=[h.barcode for h in holdings], due_on=None, note=None,
        operator=None)
    db.commit()

    items = svc.list_items(db, order.id)
    svc.return_item(db, items[0])
    db.commit()
    db.refresh(order)
    assert order.status == "ACTIVE"
    assert order.returned_count == 1

    # 剩余册全部归还 → 单据自动结清
    for item in items[1:]:
        svc.return_item(db, item)
    db.commit()
    db.refresh(order)
    assert order.status == "RETURNED"
    assert order.returned_count == 3


def test_unavailable_and_duplicate_barcodes_rejected(db):
    lib, holdings = _seed(db, 3)
    holdings[0].status = STATUS_WITHDRAWN
    db.commit()

    with pytest.raises(ValueError, match="不在架"):
        svc.create_class_loan(
            db, library_id=lib.id, class_name="一班",
            barcodes=[holdings[0].barcode, holdings[1].barcode],
            due_on=None, note=None, operator=None)

    with pytest.raises(ValueError, match="条码不存在"):
        svc.create_class_loan(
            db, library_id=lib.id, class_name="一班",
            barcodes=["NO-SUCH-1", "NO-SUCH-2"], due_on=None, note=None, operator=None)


def test_export_class_loan(db):
    lib, holdings = _seed(db, 3)
    order = svc.create_class_loan(
        db, library_id=lib.id, class_name="五年级2班",
        barcodes=[h.barcode for h in holdings], due_on=None, note=None,
        operator=None)
    db.commit()

    response = export_class_loan(order_id=order.id, db=db)
    assert response.status_code == 200
    assert response.body[:2] == b"PK"
    assert response.headers["X-Count"] == "3"
