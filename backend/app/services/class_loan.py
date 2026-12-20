# -*- coding: utf-8 -*-
"""整班借阅业务（PRD-02）。

班级图书角场景：一次扫一摞挂在班级名下、整班归还、清单打印。
本模块只做判定与 flush，**不 commit**（提交/回滚由 API 层统一掌控，与
`services/circulation.py` 同一口径）。

与个人 `loans` 台账平行：整班单有自己的单据与册明细；一册是否在借由
「个人 ACTIVE 借阅」或「整班单 ACTIVE 明细」任一判定，两套互不抢占。在借
口径真源在 `services.availability`（馆藏在借口径 SSOT）。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (CLASS_LOAN_ACTIVE, CLASS_LOAN_RETURNED, HoldingORM,
                      ITEM_ACTIVE, ITEM_RETURNED,
                      ClassLoanItemORM, ClassLoanORM, RecordORM, STATUS_AVAILABLE)
from . import availability

DEFAULT_LOAN_DAYS = 30
#: 一张整班单最多册数（与请求体 `barcodes` 上限一致）。
MAX_ITEMS_PER_ORDER = 200
#: 文本列长度上限（与 `models.class_loan` 列宽对齐）。
_LIMIT_CLASS_NAME = 64
_LIMIT_NOTE = 256
_LIMIT_CALL_NO = 64


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_holdings(db: Session, barcodes: list[str],
                      library_id: int | None) -> list[HoldingORM]:
    """按条码解析馆藏；去重、缺失/跨库抛 ValueError。"""
    seen: list[str] = []
    for bc in barcodes:
        bc = (bc or "").strip()
        if bc and bc not in seen:
            seen.append(bc)
    if not seen:
        raise ValueError("条码列表不能为空")
    if len(seen) > MAX_ITEMS_PER_ORDER:
        raise ValueError(f"一张整班借阅单最多 {MAX_ITEMS_PER_ORDER} 册，请拆分后再提交")

    q = db.query(HoldingORM).filter(HoldingORM.barcode.in_(seen))
    if library_id:
        q = q.filter(HoldingORM.library_id == library_id)
    by_barcode: dict[str, HoldingORM] = {}
    for h in q.all():
        by_barcode.setdefault(h.barcode, h)

    missing = [bc for bc in seen if bc not in by_barcode]
    if missing:
        # 与个人外借台同一口径：先区分「无此条码」与「条码属于其他图书库」。
        other = {h.barcode for h in db.query(HoldingORM)
                 .filter(HoldingORM.barcode.in_(missing)).all()}
        cross = [bc for bc in missing if bc in other]
        if cross:
            raise ValueError(f"以下条码属于其他图书库，不能跨库借出：{', '.join(cross)}")
        raise ValueError(f"条码不存在：{', '.join(missing)}")
    return [by_barcode[bc] for bc in seen]


def _lock_holdings(db: Session, holdings: list[HoldingORM]) -> list[HoldingORM]:
    """对解析出的馆藏取行锁，串行化并发整班单 / 个人外借的竞争。"""
    ids = [h.id for h in holdings]
    with db.no_autoflush:
        rows = (db.query(HoldingORM).filter(HoldingORM.id.in_(ids))
                .populate_existing().with_for_update().all())
    by_id = {h.id: h for h in rows}
    return [by_id[h.id] for h in holdings]


def create_class_loan(db: Session, *, library_id: int | None, class_name: str,
                      barcodes: list[str], due_on: date | None, note: str | None,
                      operator: str | None) -> ClassLoanORM:
    """登记一张整班借阅单：校验在册/未借出，落单据与册明细快照。"""
    holdings = _resolve_holdings(db, barcodes, library_id)
    if library_id is None:
        # 多库混合时不允许：整班单归属一个图书库
        lib_ids = {h.library_id for h in holdings}
        if len(lib_ids) > 1:
            raise ValueError("条码分属不同图书库，请先选择图书库")
        library_id = holdings[0].library_id

    # 行锁后重读，再做状态 / 在借判定（避免 check-then-act 并发窗口）。
    holdings = _lock_holdings(db, holdings)

    unavailable = [h.barcode for h in holdings if h.status != STATUS_AVAILABLE]
    if unavailable:
        raise ValueError(f"以下册不在架，不能外借：{', '.join(unavailable)}")

    busy = availability.on_loan_holding_ids(db, [h.id for h in holdings])
    if busy:
        busy_bc = [h.barcode for h in holdings if h.id in busy]
        raise ValueError(f"以下册已被借出：{', '.join(busy_bc)}")

    if due_on is None:
        due_on = date.today() + timedelta(days=DEFAULT_LOAN_DAYS)

    name = (class_name or "").strip()[:_LIMIT_CLASS_NAME]
    if not name:
        raise ValueError("班级名称不能为空")

    order = ClassLoanORM(
        library_id=library_id, class_name=name,
        note=((note or "").strip()[:_LIMIT_NOTE] or None),
        status=CLASS_LOAN_ACTIVE, due_on=due_on,
        item_count=len(holdings), returned_count=0,
        created_by=((operator or "").strip()[:64] or None),
    )
    db.add(order)
    db.flush()

    for h in holdings:
        rec = db.get(RecordORM, h.record_id)
        db.add(ClassLoanItemORM(
            class_loan_id=order.id, holding_id=h.id, record_id=h.record_id,
            barcode=(h.barcode or "")[:32],
            title=rec.title_norm if rec else None,
            call_no=(h.call_no or (rec.class_no if rec else None) or "")[:_LIMIT_CALL_NO],
            status=ITEM_ACTIVE))
    db.flush()
    return order


def list_orders(db: Session, *, status: str | None, library_id: int | None,
                offset: int = 0, limit: int = 50) -> list[ClassLoanORM]:
    stmt = select(ClassLoanORM).order_by(ClassLoanORM.id.desc())
    if status:
        stmt = stmt.where(ClassLoanORM.status == status)
    if library_id:
        stmt = stmt.where(ClassLoanORM.library_id == library_id)
    return list(db.execute(stmt.offset(offset).limit(limit)).scalars())


def get_order(db: Session, order_id: int) -> ClassLoanORM | None:
    return db.get(ClassLoanORM, order_id)


def list_items(db: Session, order_id: int) -> list[ClassLoanItemORM]:
    return list(db.execute(
        select(ClassLoanItemORM)
        .where(ClassLoanItemORM.class_loan_id == order_id)
        .order_by(ClassLoanItemORM.id)).scalars())


def return_order(db: Session, order: ClassLoanORM) -> None:
    """整班归还：在册册置已还，单据结清。**遗失册（ITEM_LOST）不计归还**。"""
    now = _now()
    items = list_items(db, order.id)
    for item in items:
        if item.status == ITEM_ACTIVE:
            item.status = ITEM_RETURNED
            item.returned_at = now
    # 引擎 session 关闭了 autoflush：先落册明细再统计在册数，否则下面读到旧状态。
    db.flush()
    active_n = _active_count(db, order.id)
    order.status = CLASS_LOAN_RETURNED
    order.returned_at = now
    order.returned_count = order.item_count - active_n
    db.flush()


def return_item(db: Session, item: ClassLoanItemORM) -> None:
    """单册归还；整单无在册册后自动结清。遗失册不参与归还。"""
    now = _now()
    if item.status != ITEM_ACTIVE:
        return
    item.status = ITEM_RETURNED
    item.returned_at = now

    # 引擎 session 关闭了 autoflush（见 app/db.py），先落册明细再统计在册数。
    db.flush()
    order = db.get(ClassLoanORM, item.class_loan_id)
    active_n = _active_count(db, order.id)
    has_active = active_n > 0
    order.returned_count = order.item_count - active_n
    if not has_active:
        order.status = CLASS_LOAN_RETURNED
        order.returned_at = now
    db.flush()


def _active_count(db: Session, order_id: int) -> int:
    return len(list(db.execute(
        select(ClassLoanItemORM).where(
            ClassLoanItemORM.class_loan_id == order_id,
            ClassLoanItemORM.status == ITEM_ACTIVE)).scalars()))


def order_dict(order: ClassLoanORM, items: list[ClassLoanItemORM] | None = None) -> dict:
    d = {
        "id": order.id,
        "library_id": order.library_id,
        "class_name": order.class_name,
        "note": order.note,
        "status": order.status,
        "due_on": order.due_on.isoformat(),
        "loaned_at": order.loaned_at.isoformat(),
        "returned_at": order.returned_at.isoformat() if order.returned_at else None,
        "item_count": order.item_count,
        "returned_count": order.returned_count,
        "created_by": order.created_by,
    }
    if items is not None:
        d["items"] = [item_dict(i) for i in items]
    return d


def item_dict(item: ClassLoanItemORM) -> dict:
    return {
        "id": item.id,
        "holding_id": item.holding_id,
        "record_id": item.record_id,
        "barcode": item.barcode,
        "title": item.title,
        "call_no": item.call_no,
        "status": item.status,
        "returned_at": item.returned_at.isoformat() if item.returned_at else None,
    }
