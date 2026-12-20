# -*- coding: utf-8 -*-
"""整班借阅（班级图书角）接口：批量借出、整班归还、清单导出（PRD-02）。

与个人借阅台 `/api/circulation/loans` 平行；权限归 `circulation`（借还台）模块。
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.operator import operator_of
from ..core.route_meta import api
from ..db import get_db
from ..models import ClassLoanItemORM, ClassLoanORM
from ..services import class_loan as svc
from .common import xlsx_response

router = APIRouter(prefix="/circulation/class-loans", tags=["class-loan"])


class ClassLoanCreate(BaseModel):
    library_id: int | None = None
    class_name: str = Field(min_length=1, max_length=64)
    barcodes: list[str] = Field(min_length=1, max_length=200)
    due_on: date | None = None
    note: str | None = Field(None, max_length=256)


def _order_or_404(db: Session, order_id: int) -> ClassLoanORM:
    order = svc.get_order(db, order_id)
    if order is None:
        raise HTTPException(404, f"整班借阅单不存在：{order_id}")
    return order


@router.post("")
@api(module="circulation")
def create_class_loan(payload: ClassLoanCreate, request: Request,
                      db: Session = Depends(get_db)):
    """登记整班借阅单：一次扫一摞，挂在班级名下。"""
    try:
        order = svc.create_class_loan(
            db, library_id=payload.library_id, class_name=payload.class_name,
            barcodes=payload.barcodes, due_on=payload.due_on, note=payload.note,
            operator=operator_of(request))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    except IntegrityError:
        # 部分唯一索引兜底：并发下同一册同时进了另一张在借整班单 / 个人外借。
        db.rollback()
        raise HTTPException(409, "该册已在另一张在借单据中，请刷新后重试")
    db.commit()
    return svc.order_dict(order, svc.list_items(db, order.id))


@router.get("")
@api(module="circulation")
def list_class_loans(status: str | None = Query(None),
                     library_id: int | None = None,
                     page: int = Query(1, ge=1),
                     page_size: int = Query(50, ge=1, le=200),
                     db: Session = Depends(get_db)):
    """整班借阅单列表（在借 / 已归还）。"""
    offset = (page - 1) * page_size
    orders = svc.list_orders(db, status=status, library_id=library_id,
                              offset=offset, limit=page_size)
    return {"items": [svc.order_dict(o) for o in orders], "page": page,
            "page_size": page_size}


@router.get("/{order_id}")
@api(module="circulation")
def class_loan_detail(order_id: int, db: Session = Depends(get_db)):
    """单据详情：含册明细清单。"""
    order = _order_or_404(db, order_id)
    return svc.order_dict(order, svc.list_items(db, order.id))


@router.post("/{order_id}/return")
@api(module="circulation")
def return_class_loan(order_id: int, db: Session = Depends(get_db)):
    """整班归还：单据在册全部结清。"""
    order = _order_or_404(db, order_id)
    if order.status == "RETURNED":
        return svc.order_dict(order, svc.list_items(db, order.id))
    svc.return_order(db, order)
    db.commit()
    return svc.order_dict(order, svc.list_items(db, order.id))


@router.post("/{order_id}/items/{item_id}/return")
@api(module="circulation")
def return_class_loan_item(order_id: int, item_id: int,
                          db: Session = Depends(get_db)):
    """单册归还；整单无在册册后自动结清。"""
    _order_or_404(db, order_id)
    item = db.get(ClassLoanItemORM, item_id)
    if item is None or item.class_loan_id != order_id:
        raise HTTPException(404, "明细不存在")
    svc.return_item(db, item)
    db.commit()
    return svc.order_dict(svc.get_order(db, order_id), svc.list_items(db, order_id))


@router.get("/{order_id}/export")
@api(module="circulation")
def export_class_loan(order_id: int, db: Session = Depends(get_db)):
    """导出班级借阅清单（可直接打印交材料）。"""
    import openpyxl

    order = _order_or_404(db, order_id)
    items = svc.list_items(db, order.id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "借阅清单"
    ws.append([f"整班借阅清单：{order.class_name}"])
    ws.append([f"借阅日期：{order.loaned_at.date().isoformat()}    应还日期：{order.due_on.isoformat()}    "
               f"册数：{order.item_count}    状态：{order.status}"])
    ws.append(["序号", "条码", "题名", "索书号", "状态", "归还时间"])
    for i, item in enumerate(items, start=1):
        ws.append([i, item.barcode, item.title, item.call_no, item.status,
                   item.returned_at.date().isoformat() if item.returned_at else ""])
    ws.append(["合计", "", "", "", f"{order.returned_count}/{order.item_count}", ""])

    return xlsx_response(wb, f"整班借阅清单-{order.class_name}-{order.id}.xlsx",
                         count=len(items))
