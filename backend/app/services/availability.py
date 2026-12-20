# -*- coding: utf-8 -*-
"""馆藏「在借 / 可借」口径 SSOT（契约：馆藏在借口径 SSOT）。

## 唯一判定口径

- **在借** = 个人 ACTIVE（`loans.status = ACTIVE`）∪ 整班 ACTIVE
  （`class_loan_items.status = ACTIVE`）。两条台账互斥，判定时**都要查**：
  只查个人台账会漏掉整班在借的册（§4.3 ① 整班借阅互斥缺口）。
- **在架** = `holdings.status = AVAILABLE`；**可借** = 在架且未在借。

本模块只做只读投影：不 commit、不改处置状态、不加业务锁（调用方已持有的
行锁 / 书目锁不受影响）。其它模块（预约、推荐、盘点、工作台、生命周期守卫、
整班单放行前校验）一律转调这里，不再各自拼 `status == ACTIVE` 的查询。
"""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.orm import Session

from ..models import (ITEM_ACTIVE, LOAN_ACTIVE, STATUS_AVAILABLE,
                      ClassLoanItemORM, HoldingORM, LoanORM)


def on_loan_holding_ids(db: Session, holding_ids: Iterable[int]) -> set[int]:
    """一批馆藏中「已在借」的 id（个人 ACTIVE ∪ 整班 ACTIVE）。

    传入空集 → 返回空集，不发查询。
    """
    ids = [int(i) for i in holding_ids if i is not None]
    if not ids:
        return set()
    personal = {hid for (hid,) in
                db.query(LoanORM.holding_id)
                .filter(LoanORM.holding_id.in_(ids),
                        LoanORM.status == LOAN_ACTIVE).all()}
    class_active = {hid for (hid,) in
                    db.query(ClassLoanItemORM.holding_id)
                    .filter(ClassLoanItemORM.holding_id.in_(ids),
                            ClassLoanItemORM.status == ITEM_ACTIVE).all()}
    return personal | class_active


def holding_on_loan(db: Session, holding_id: int) -> bool:
    """单册是否在借（个人 ACTIVE ∪ 整班 ACTIVE）。"""
    if holding_id is None:
        return False
    return int(holding_id) in on_loan_holding_ids(db, [holding_id])


def _avail_holdings(db: Session, record_ids: list[int]):
    """指定书目下 `status = AVAILABLE` 的在册馆藏：`(holding_id, record_id)`。"""
    if not record_ids:
        return []
    return (db.query(HoldingORM.id, HoldingORM.record_id)
            .filter(HoldingORM.record_id.in_(record_ids),
                    HoldingORM.status == STATUS_AVAILABLE).all())


def available_copies(db: Session, record_id: int) -> int:
    """单条书目的可借册数：在架馆藏 − 在借（个人 ∪ 整班）。"""
    return available_copies_many(db, [record_id]).get(record_id, 0)


def available_copies_many(db: Session, record_ids: Iterable[int]) -> dict[int, int]:
    """批量可借册数：`{record_id: 可借数}`；未传 / 无在架册的书目返回 0。"""
    ids = sorted({int(r) for r in record_ids if r is not None})
    if not ids:
        return {}
    holdings = _avail_holdings(db, ids)
    if not holdings:
        return {rid: 0 for rid in ids}
    on_loan = on_loan_holding_ids(db, [h[0] for h in holdings])
    out: dict[int, int] = {}
    for hid, rid in holdings:
        if hid not in on_loan:
            out[rid] = out.get(rid, 0) + 1
    for rid in ids:
        out.setdefault(rid, 0)
    return out
