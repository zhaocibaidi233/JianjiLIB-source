# -*- coding: utf-8 -*-
"""PRD-01 达标评估报表：指标口径与导出校验。

种子数据固定落在 2026 年度窗口内（部分落在窗口外），核对：
- 存量：在架册数 / 在册读者数 / 种数；
- 年度流量：新增册数、借出册次、有借阅读者数、剔旧 / 遗失册数；
- 派生比率：生均藏书量、流通率、读者借阅率、人均借阅册次、剔旧率；
- 分类占比按中图法一级大类归并；
- 空库时分母为 0 不除零；导出响应为 xlsx 且带分类行数。
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from app.api.stats import assessment_export, assessment_report
from app.models import (BookLibrary, HoldingORM, LoanORM, ReaderORM, RecordORM,
                        STATUS_AVAILABLE, STATUS_LOST, STATUS_WITHDRAWN)
from app.services import assessment as svc

UTC = timezone.utc


def _dt(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, 10, 0, tzinfo=UTC)


def _seed(db):
    lib = BookLibrary(name="评估测试库")
    db.add(lib)
    db.flush()

    def record(rid: int, class_no: str):
        r = RecordORM(
            library_id=lib.id, marc_raw=b"", leader=" " * 24, fields=[],
            source="test", class_no=class_no, title_norm=f"书目{rid}",
        )
        db.add(r)
        db.flush()
        return r

    def holding(rid: int, class_no: str, status: str, *, acquired=None,
                withdrawn=None, barcode: str):
        r = record(rid, class_no)
        h = HoldingORM(
            record_id=r.id, library_id=lib.id, barcode=barcode,
            accession_no=barcode, acquired_at=acquired, call_no=f"{class_no}/1",
            status=status, withdrawn_at=withdrawn,
        )
        db.add(h)
        db.flush()
        return r, h

    # 4 册 2026 年入藏（I 类 2、G 类 2）
    holding(1, "I247", STATUS_AVAILABLE, acquired=_dt(2026, 3, 1), barcode="H1")
    holding(2, "I247", STATUS_AVAILABLE, acquired=_dt(2026, 3, 1), barcode="H2")
    holding(3, "G624", STATUS_AVAILABLE, acquired=_dt(2026, 3, 1), barcode="H3")
    holding(4, "G624", STATUS_AVAILABLE, acquired=_dt(2026, 3, 1), barcode="H4")
    # 1 册 2025 年入藏、仍在架（存量计入，年度新增不计）
    holding(5, "I247", STATUS_AVAILABLE, acquired=_dt(2025, 12, 20), barcode="H5")
    # 2026 剔旧 1 册；2026 遗失 1 册；2025 剔旧 1 册（不计入 2026）
    holding(6, "I247", STATUS_WITHDRAWN, withdrawn=_dt(2026, 5, 1), barcode="H6")
    holding(7, "G624", STATUS_LOST, withdrawn=_dt(2026, 5, 2), barcode="H7")
    holding(8, "G624", STATUS_WITHDRAWN, withdrawn=_dt(2025, 6, 1), barcode="H8")

    readers = []
    for i, status in enumerate(("ACTIVE", "ACTIVE", "ACTIVE", "INACTIVE"), start=1):
        rd = ReaderORM(library_id=lib.id, card_no=f"R{i}", name=f"读者{i}",
                       reader_type="student", status=status)
        db.add(rd)
        db.flush()
        readers.append(rd)

    def loan(rid: int, reader_id: int, loaned: datetime, barcode: str):
        l = LoanORM(
            library_id=lib.id, holding_id=rid, record_id=rid, reader_id=reader_id,
            barcode=barcode, title=f"书目{rid}", reader_card_no=f"R{reader_id}",
            reader_name=f"读者{reader_id}", loaned_at=loaned, due_on=date(2026, 6, 1),
            status="RETURNED",
        )
        db.add(l)
        db.flush()

    loan(1, 1, _dt(2026, 4, 1), "H1")
    loan(2, 2, _dt(2026, 4, 1), "H2")
    loan(1, 1, _dt(2026, 4, 2), "H1")
    loan(3, 3, _dt(2025, 12, 30), "H3")  # 上一年度，不计入 2026
    db.commit()
    return lib


def test_assessment_metrics(db):
    lib = _seed(db)
    data = svc.build_assessment(db, 2026, lib.id)

    counts = data["counts"]
    assert counts["stock_copies"] == 5
    assert counts["active_readers"] == 3
    assert counts["titles"] == 8
    assert counts["new_copies_year"] == 4
    assert counts["loans_year"] == 3
    assert counts["borrowers_year"] == 2
    assert counts["withdrawn_year"] == 1
    assert counts["lost_year"] == 1
    # 年初 ≈ 在架 + 本年剔旧 + 本年遗失 − 本年新增：5 + 1 + 1 − 4 = 3
    assert counts["stock_begin_approx"] == 3

    m = data["metrics"]
    assert m["copies_per_reader"]["value"] == round(5 / 3, 2)
    assert m["circulation_rate"]["value"] == round(3 / 5, 2)
    assert m["reader_borrow_rate"]["value"] == round(2 / 3, 4)
    assert m["copies_per_reader_loan"]["value"] == round(3 / 3, 2)
    assert m["withdrawal_rate"]["value"] == round(1 / 3, 4)

    # 分子 / 分母随响应返回，便于交材料核对
    assert m["copies_per_reader"]["numerator"] == {"stock_copies": 5}
    assert m["copies_per_reader"]["denominator"] == {"active_readers": 3}
    assert m["reader_borrow_rate"]["numerator"] == {"borrowers_year": 2}

    share = {r["key"]: r for r in data["class_share"]["rows"]}
    assert share["I"]["copies"] == 3 and share["I"]["titles"] == 3
    assert share["G"]["copies"] == 2 and share["G"]["titles"] == 2
    assert data["class_share"]["total_copies"] == 5
    assert abs(sum(r["percent"] for r in data["class_share"]["rows"]) - 100.0) < 0.2


def test_assessment_empty_database_no_division_error(db):
    """空库：分母为 0 时比率为 None，不抛除零。"""
    data = svc.build_assessment(db, 2026)
    counts = data["counts"]
    assert counts == {"stock_copies": 0, "active_readers": 0, "titles": 0,
                      "new_copies_year": 0, "loans_year": 0, "borrowers_year": 0,
                      "withdrawn_year": 0, "lost_year": 0, "stock_begin_approx": 0}
    for m in data["metrics"].values():
        if m["unit"] in ("册/人", "册次/册", "比例", "册次/人"):
            assert m["value"] is None


def test_assessment_endpoint_and_export(db):
    lib = _seed(db)
    report = assessment_report(year=2026, library_id=lib.id, db=db)
    assert report["year"] == 2026
    assert report["metrics"]["circulation_rate"]["value"] == 0.6

    response = assessment_export(year=2026, library_id=lib.id, db=db)
    assert response.status_code == 200
    assert response.headers["content-type"].endswith(
        "spreadsheetml.sheet")
    # xlsx 是 zip 包，魔数 PK
    assert response.body[:2] == b"PK"
    assert response.headers["X-Count"] == "2"  # I / G 两个大类
