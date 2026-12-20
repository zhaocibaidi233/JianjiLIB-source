# -*- coding: utf-8 -*-
"""B4 P0 一致性：在借口径 SSOT（个人 ACTIVE ∪ 整班 ACTIVE）。

契约「馆藏在借口径 SSOT」：`holding_on_loan` / `available_copies_many` 是唯一判定，
个人借阅、整班单、预约、推荐、盘点、工作台都转调同一口径。本钉死：

- 个人 ACTIVE 与整班 ACTIVE 都计入在借，可借册数两边都扣；
- 双向互斥：个人在借的册不能进整班单，整班在借的册不能被个人外借；
- 记录投影的可借册数与 SSOT 逐字相等。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.models import (ITEM_ACTIVE, LOAN_ACTIVE,
                        HoldingORM, LoanORM)
from app.services import availability, circulation, class_loan, record_projection
from conftest import make_library, make_reader, make_record


def _seed_three_holdings(db):
    lib = make_library(db, "口径测试库")
    record, h1 = make_record(db, lib.id, title="三册本", barcode="TC00001")
    h2 = HoldingORM(record_id=record.id, library_id=lib.id, barcode="TC00002",
                    accession_no="TC00002", call_no="I247/2", status="AVAILABLE",
                    acquired_at=datetime.now(timezone.utc))
    h3 = HoldingORM(record_id=record.id, library_id=lib.id, barcode="TC00003",
                    accession_no="TC00003", call_no="I247/3", status="AVAILABLE",
                    acquired_at=datetime.now(timezone.utc))
    db.add_all([h2, h3])
    db.flush()
    return lib, record, [h1, h2, h3]


def _personal_loan(db, lib, reader, holding):
    db.add(LoanORM(
        library_id=lib.id, holding_id=holding.id, record_id=holding.record_id,
        reader_id=reader.id, barcode=holding.barcode, title="三册本",
        reader_card_no=reader.card_no, reader_name=reader.name,
        loaned_at=datetime.now(timezone.utc),
        due_on=date.today() + timedelta(days=30), status=LOAN_ACTIVE))
    db.flush()


def test_available_copies_subtracts_personal_and_class_active(db):
    lib, record, holdings = _seed_three_holdings(db)
    reader = make_reader(db, lib.id, card_no="RC0001")
    _personal_loan(db, lib, reader, holdings[0])

    # 第二册进整班单（ACTIVE 明细）
    order = class_loan.create_class_loan(
        db, library_id=lib.id, class_name="三年级1班",
        barcodes=[holdings[1].barcode], due_on=None, note=None, operator="tester")
    db.flush()
    items = class_loan.list_items(db, order.id)
    assert items[0].status == ITEM_ACTIVE

    # 只剩第三册可借
    assert availability.available_copies(db, record.id) == 1
    assert availability.on_loan_holding_ids(
        db, [h.id for h in holdings]) == {holdings[0].id, holdings[1].id}
    assert availability.holding_on_loan(db, holdings[2].id) is False


def test_class_loan_rejects_personal_active_holding(db):
    lib, record, holdings = _seed_three_holdings(db)
    reader = make_reader(db, lib.id, card_no="RC0002")
    _personal_loan(db, lib, reader, holdings[0])

    with pytest.raises(ValueError, match="已被借出"):
        class_loan.create_class_loan(
            db, library_id=lib.id, class_name="二年级2班",
            barcodes=[holdings[0].barcode], due_on=None, note=None, operator=None)


def test_personal_borrow_rejects_class_active_holding(db):
    lib, record, holdings = _seed_three_holdings(db)
    reader = make_reader(db, lib.id, card_no="RC0003")
    class_loan.create_class_loan(
        db, library_id=lib.id, class_name="一年级1班",
        barcodes=[holdings[0].barcode], due_on=None, note=None, operator="tester")

    rules = circulation.rules_value(db)
    with pytest.raises(ValueError, match="已外借|整班"):
        circulation.borrow(db, reader=reader, holding=holdings[0],
                           title=record.title_norm, rules=rules, operator="tester")


def test_projection_available_copies_matches_ssot(db):
    lib, record, holdings = _seed_three_holdings(db)
    reader = make_reader(db, lib.id, card_no="RC0004")
    _personal_loan(db, lib, reader, holdings[0])

    assert record_projection.available_copies(db, record.id) == 2
    assert availability.available_copies(db, record.id) == 2
    assert record_projection.available_copies(db, record.id) == \
        availability.available_copies(db, record.id)


def test_class_return_releases_holding(db):
    lib, record, holdings = _seed_three_holdings(db)
    order = class_loan.create_class_loan(
        db, library_id=lib.id, class_name="三年级3班",
        barcodes=[holdings[0].barcode], due_on=None, note=None, operator="tester")
    db.flush()
    assert availability.holding_on_loan(db, holdings[0].id) is True

    class_loan.return_order(db, order)
    db.flush()
    assert availability.holding_on_loan(db, holdings[0].id) is False
    assert availability.available_copies(db, record.id) == 3
