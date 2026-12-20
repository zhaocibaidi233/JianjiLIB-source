# -*- coding: utf-8 -*-
"""总括登录 / 个别登录账（教基〔2018〕5号第十六条）。

- 总括登录：按 accession_batch_no 汇总种数、册数、金额、入藏日期范围。
- 个别登录：逐册登录号、条码、题名、索书号、价格、入藏日期、来源、馆藏地。

两本账是**资产台账**，包含已注销/遗失/停流通的册；不是 905（905 只含可流通册）。

金额口径与统计页 / 财产登记一致：取**记录级**冗余列 `records.price`，按本馆默认
币种过滤；不再用册级 `holdings.price`（它不带币种，跨币种相加会虚高）。
"""
from __future__ import annotations

from datetime import datetime, time

from fastapi import APIRouter, Depends, HTTPException, Query
from openpyxl import Workbook
from sqlalchemy import case, distinct, func
from sqlalchemy.orm import Session

from ..core.pricing import record_price
from ..core.route_meta import api
from ..db import get_db
from ..models import BookLibrary, HoldingORM, RecordORM
from ..services import dictionaries as dicts
from ..services.book_libraries import resolve_library
from .common import xlsx_response

router = APIRouter(prefix="/accession", tags=["accession"])


def _parse_day(value: str | None, field: str):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, f"{field} 必须是 YYYY-MM-DD")


def _library(db: Session, library_id: int | None) -> BookLibrary:
    try:
        return resolve_library(db, library_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _base_query(db: Session, lib: BookLibrary, batch_no: str | None,
                d_from, d_to):
    q = (db.query(HoldingORM, RecordORM)
         .join(RecordORM, HoldingORM.record_id == RecordORM.id)
         .filter(HoldingORM.library_id == lib.id))
    if batch_no:
        q = q.filter(HoldingORM.accession_batch_no == batch_no)
    if d_from:
        q = q.filter(HoldingORM.acquired_at >= datetime.combine(d_from, time.min))
    if d_to:
        q = q.filter(HoldingORM.acquired_at < datetime.combine(d_to, time.max))
    return q


def _price_expr(currency: str):
    """记录级定价求和表达式：币种不符按 0 计（与 record_price 同口径）。"""
    return func.coalesce(func.sum(case(
        (RecordORM.price_currency == currency, RecordORM.price), else_=0)), 0)


@router.get("/summary")
@api(module="stats", level="read", capability="report.accession")
def accession_summary(library_id: int | None = None,
                      batch_no: str | None = None,
                      date_from: str | None = None,
                      date_to: str | None = None,
                      db: Session = Depends(get_db)):
    lib = _library(db, library_id)
    d_from = _parse_day(date_from, "date_from")
    d_to = _parse_day(date_to, "date_to")
    currency = dicts.default_currency(db)

    batch_key = func.coalesce(
        func.nullif(HoldingORM.accession_batch_no, ""), "未分批")
    q = (db.query(batch_key,
                  func.count(distinct(HoldingORM.record_id)),
                  func.count(HoldingORM.id),
                  _price_expr(currency),
                  func.min(HoldingORM.acquired_at),
                  func.max(HoldingORM.acquired_at))
         .join(RecordORM, HoldingORM.record_id == RecordORM.id)
         .filter(HoldingORM.library_id == lib.id))
    if batch_no:
        q = q.filter(HoldingORM.accession_batch_no == batch_no)
    q = q.group_by(batch_key).order_by(batch_key)
    if d_from:
        q = q.filter(HoldingORM.acquired_at >= datetime.combine(d_from, time.min))
    if d_to:
        q = q.filter(HoldingORM.acquired_at < datetime.combine(d_to, time.max))

    rows = []
    for batch, titles, copies, amount, first_at, last_at in q.all():
        rows.append({
            "batch_no": batch or "未分批",
            "titles": int(titles or 0),
            "copies": int(copies or 0),
            "amount": float(amount or 0),
            "first_at": first_at.isoformat() if first_at else None,
            "last_at": last_at.isoformat() if last_at else None,
        })

    # 总种数 = 全筛选条件下的 distinct record_id，不能把各批次种数直接相加
    # （同一条记录跨批补订时会被重复计入）。
    total_titles = (db.query(func.count(distinct(HoldingORM.record_id)))
                    .filter(HoldingORM.library_id == lib.id))
    if batch_no:
        total_titles = total_titles.filter(
            HoldingORM.accession_batch_no == batch_no)
    if d_from:
        total_titles = total_titles.filter(
            HoldingORM.acquired_at >= datetime.combine(d_from, time.min))
    if d_to:
        total_titles = total_titles.filter(
            HoldingORM.acquired_at < datetime.combine(d_to, time.max))

    return {"library": {"id": lib.id, "name": lib.name},
            "currency": currency,
            "summary": {
                "batches": len(rows),
                "titles": int(total_titles.scalar() or 0),
                "copies": sum(x["copies"] for x in rows),
                "amount": round(sum(x["amount"] for x in rows), 2),
            },
            "batches": rows}


@router.get("/items")
@api(module="stats", level="read", capability="report.accession")
def accession_items(library_id: int | None = None,
                    batch_no: str | None = None,
                    date_from: str | None = None,
                    date_to: str | None = None,
                    limit: int = Query(200, ge=1, le=1000),
                    offset: int = Query(0, ge=0),
                    db: Session = Depends(get_db)):
    lib = _library(db, library_id)
    d_from = _parse_day(date_from, "date_from")
    d_to = _parse_day(date_to, "date_to")
    currency = dicts.default_currency(db)
    q = (_base_query(db, lib, batch_no, d_from, d_to)
         .order_by(HoldingORM.acquired_at, HoldingORM.accession_no, HoldingORM.id))
    total = q.count()
    rows = []
    for h, r in q.offset(offset).limit(limit).all():
        rows.append({
            "id": h.id,
            "accession_no": h.accession_no or h.barcode,
            "barcode": h.barcode,
            "record_id": h.record_id,
            "title": r.title_norm or "",
            "call_no": h.call_no,
            "price": record_price(r, currency),
            "acquired_at": h.acquired_at.isoformat() if h.acquired_at else None,
            "source": h.source or r.source,
            "location": h.location,
            "status": h.status,
        })
    return {"library": {"id": lib.id, "name": lib.name},
            "total": total, "items": rows}


@router.get("/export")
@api(module="stats", capability="report.accession")
def export_accession(library_id: int | None = None,
                     batch_no: str | None = None,
                     date_from: str | None = None,
                     date_to: str | None = None,
                     db: Session = Depends(get_db)):
    """导出两页 Excel：总括登录 + 个别登录。"""
    # 总括页也跟随批次筛选；口径与 summary 接口一致。
    summary = accession_summary(library_id, batch_no, date_from, date_to, db)
    lib = _library(db, library_id)
    d_from = _parse_day(date_from, "date_from")
    d_to = _parse_day(date_to, "date_to")
    currency = dicts.default_currency(db)

    q = (_base_query(db, lib, batch_no, d_from, d_to)
         .order_by(HoldingORM.acquired_at, HoldingORM.accession_no, HoldingORM.id)
         .yield_per(200))

    wb = Workbook()
    ws = wb.active
    ws.title = "总括登录"
    ws.append(["批次号", "种数", "册数", "金额", "币种", "首次入藏", "最后入藏"])
    for row in summary["batches"]:
        ws.append([row["batch_no"], row["titles"], row["copies"], row["amount"],
                   currency, row["first_at"] or "", row["last_at"] or ""])
    ws.append(["合计", summary["summary"]["titles"],
               summary["summary"]["copies"], summary["summary"]["amount"],
               currency, "", ""])

    ws2 = wb.create_sheet("个别登录")
    ws2.append(["登录号", "条码", "题名", "索书号", "价格", "入藏日期",
                "来源", "馆藏地", "状态"])
    copies = 0
    for h, r in q:
        ws2.append([h.accession_no or h.barcode or "", h.barcode or "",
                    r.title_norm or "", h.call_no or "",
                    record_price(r, currency),
                    h.acquired_at.isoformat() if h.acquired_at else "",
                    h.source or r.source or "", h.location or "", h.status])
        copies += 1
    for sheet in (ws, ws2):
        sheet.freeze_panes = "A2"
    name = f"{summary['library']['name']}-登录账"
    return xlsx_response(wb, f"{name}.xlsx", count=copies)
