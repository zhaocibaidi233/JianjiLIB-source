# -*- coding: utf-8 -*-
"""PRD-03 逾期触达：催还单分组口径与清单导出校验。"""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta, timezone

import openpyxl

from app.api.circulation import export_overdue, overdue_notices
from app.models import LOAN_ACTIVE, LOAN_RETURNED, LoanORM
from conftest import make_library, make_reader, make_record


def _seed(db):
    lib = make_library(db, "逾期测试库")
    reader = make_reader(db, lib.id, card_no="RR0001", name="张三")
    holdings = []
    for i in range(4):
        _, h = make_record(db, lib.id, title=f"逾期书目{i+1}", barcode=f"OD{i:05d}")
        holdings.append(h)

    today = date.today()

    def loan(holding, due: date, status: str, reader_id: int):
        db.add(LoanORM(
            library_id=lib.id, holding_id=holding.id, record_id=holding.record_id,
            reader_id=reader_id, barcode=holding.barcode, title=f"书目{holding.id}",
            reader_card_no=reader.card_no, reader_name=reader.name,
            loaned_at=datetime.now(timezone.utc) - timedelta(days=40),
            due_on=due, status=status,
        ))

    loan(holdings[0], today - timedelta(days=20), LOAN_ACTIVE, reader.id)  # 逾期
    loan(holdings[1], today - timedelta(days=5), LOAN_ACTIVE, reader.id)   # 逾期（同读者）
    loan(holdings[2], today + timedelta(days=1), LOAN_ACTIVE, reader.id)   # 未到期
    loan(holdings[3], today - timedelta(days=30), LOAN_RETURNED, reader.id)  # 已归还
    db.commit()
    return lib, reader


def test_overdue_notices_group_active_overdue_only(db):
    lib, reader = _seed(db)
    notices = overdue_notices(library_id=lib.id, db=db)

    assert notices["total_readers"] == 1
    assert notices["total_loans"] == 2
    group = notices["readers"][0]
    assert group["reader_id"] == reader.id
    assert group["count"] == 2
    assert group["max_days_overdue"] == 20
    assert {x["barcode"] for x in group["items"]} == {"OD00000", "OD00001"}


def test_overdue_export_rows_match_notices(db):
    lib, _ = _seed(db)
    response = export_overdue(library_id=lib.id, db=db)
    assert response.status_code == 200
    assert response.body[:2] == b"PK"

    wb = openpyxl.load_workbook(io.BytesIO(response.body))
    ws = wb["逾期清单"]
    # 表头 + 2 条逾期行（未到期 / 已归还不进清单）
    assert ws.max_row == 3
    barcodes = {ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)}
    assert barcodes == {"OD00000", "OD00001"}
