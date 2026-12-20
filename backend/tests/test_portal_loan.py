# -*- coding: utf-8 -*-
"""PRD-04 门户自助借还：读者扫码借书 / 归还口径校验。"""
from __future__ import annotations

import pytest

from app.api.portal import (PortalBarcodeIn, portal_borrow, portal_return)
from app.models import LOAN_ACTIVE, LOAN_RETURNED, Setting
from conftest import make_library, make_reader, make_record


def _enable_remote_loan(db):
    """打开「远程自助借/还」开关（生产默认关；这里走直调服务，需要显式开启）。"""
    row = db.get(Setting, "portal")
    if row is None:
        db.add(Setting(key="portal", value={"remote_self_loan": True}))
    else:
        row.value = {**(row.value or {}), "remote_self_loan": True}
    db.commit()


def _seed(db, holdings: int = 3):
    lib = make_library(db, "门户借还库")
    reader = make_reader(db, lib.id, card_no="PR0001", name="门户读者")
    records = []
    for i in range(holdings):
        rec, h = make_record(db, lib.id, title=f"门户书目{i+1}", barcode=f"PB{i:05d}")
        records.append((rec, h))
    db.commit()
    _enable_remote_loan(db)
    return lib, reader, records


def test_portal_borrow_and_return(db):
    lib, reader, records = _seed(db)
    rec, holding = records[0]

    created = portal_borrow(PortalBarcodeIn(barcode=holding.barcode),
                            reader=reader, db=db)
    loan = created["loan"]
    assert loan["status"] == LOAN_ACTIVE
    assert loan["reader_id"] == reader.id
    assert loan["holding_id"] == holding.id

    result = portal_return(PortalBarcodeIn(barcode=holding.barcode),
                           reader=reader, db=db)
    assert result["loan"]["status"] == LOAN_RETURNED
    # 刚借即还，未逾期
    assert result["overdue"] is False


def test_portal_borrow_enforces_max_items(db):
    lib, reader, records = _seed(db, holdings=3)
    # 学生默认额度 2 册；前两册借出成功，第三册应被规则拦下
    for _, h in records[:2]:
        portal_borrow(PortalBarcodeIn(barcode=h.barcode), reader=reader, db=db)
    with pytest.raises(Exception, match="达到上限|上限"):
        portal_borrow(PortalBarcodeIn(barcode=records[2][1].barcode),
                      reader=reader, db=db)


def test_portal_return_rejects_other_reader_loan(db):
    lib, reader, records = _seed(db)
    other = make_reader(db, lib.id, card_no="PR0002", name="他人")
    _, holding = records[0]
    portal_borrow(PortalBarcodeIn(barcode=holding.barcode), reader=other, db=db)

    with pytest.raises(Exception, match="不在你名下"):
        portal_return(PortalBarcodeIn(barcode=holding.barcode),
                      reader=reader, db=db)


def test_portal_borrow_unknown_barcode(db):
    lib, reader, _ = _seed(db)
    with pytest.raises(Exception, match="条码不存在"):
        portal_borrow(PortalBarcodeIn(barcode="NO-SUCH"), reader=reader, db=db)
