# -*- coding: utf-8 -*-
"""达标评估报表指标计算（PRD-01）。

汇总生均藏书量、年度新增、分类占比、流通率、读者借阅率、剔旧率等评估指标，
供 `/api/stats/assessment` 与其 Excel 导出共用。服务层只做 SQL 聚合 + 轻量归并，
不把馆藏/台账整行拉进内存。

## 口径（所有指标的分母与分子都在返回结果里显式给出，便于交材料时核对）

- **统计年度窗口**：本地时间 `[Y-01-01 00:00:00, (Y+1)-01-01 00:00:00)`，边界按
  `core.dates.local_day_start` 换算成 UTC，避免按 UTC 切年把晚间记录算到上一年。
- **在架馆藏**：`holdings.status = AVAILABLE`（已注销/遗失/停流通不计入）。
- **在册读者**：`readers.status != INACTIVE`（暂停借阅的读者仍在册；已注销读者不计入）。
- **年度借出册次**：`loans.loaned_at` 落在年度窗口内的台账行数（含已归还/遗失，
  借出事件本身计一次）。
- **剔旧**：`holdings.status = WITHDRAWN`（剔旧/损毁/注销）；遗失 `LOST` 单列备查，
  不进剔旧分子。
- **年初馆藏**：库内无历史快照，以「当前在架 + 本年剔旧 + 本年遗失」近似（剔除前的
  年初存量）；该近似在报表附注与返回的 `definitions` 里写明。

指标值为比例时统一返回小数（如 0.62），前端需要百分比时自行 ×100；分母为 0 时
`value` 返回 `None`，不做除零。
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.dates import local_day_start
from ..models import (CLCClass, HoldingORM, LoanORM, ReaderORM, RecordORM,
                      READER_INACTIVE, STATUS_AVAILABLE, STATUS_LOST,
                      STATUS_WITHDRAWN)

UNCLASSIFIED = "(未分类)"

#: 指标键 → 口径说明（返回结果 `definitions` 与 Excel 附注共用同一份文案）。
DEFINITIONS: dict[str, str] = {
    "copies_per_reader": "生均藏书量 = 当前在架馆藏总册数 ÷ 在册读者数（暂停借阅仍计入在册；单位：册/人）。",
    "new_copies_year": "年度新增 = 统计年度内入藏（acquired_at）的馆藏册数；入藏日期缺失的历史册不计入。",
    "circulation_rate": "流通率 = 年度借出册次 ÷ 当前在架馆藏总册数（单位：册次/册；借出台账含已归还与遗失记录，按借出时间计）。",
    "reader_borrow_rate": "读者借阅率 = 年度有借阅记录的读者数 ÷ 在册读者数（比例，非百分比）。",
    "copies_per_reader_loan": "人均借阅册次（参考）= 年度借出册次 ÷ 在册读者数（单位：册次/人）。",
    "withdrawal_rate": "剔旧率 = 年度剔旧/注销册数（WITHDRAWN，不含遗失）÷ 年初馆藏册数；年初馆藏无快照，按「当前在架 + 本年剔旧 + 本年遗失 − 本年新增」近似，遗失册数单列备查。",
}


def _year_window(year: int) -> tuple[datetime, datetime]:
    """年度窗口的 UTC 边界（左闭右开）。"""
    return local_day_start(date(year, 1, 1)), local_day_start(date(year + 1, 1, 1))


def _ratio(numerator: int, denominator: int, ndigits: int = 2) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, ndigits)


def _class_labels(db: Session) -> dict[str, str]:
    """中图法一级大类首字母 → 类名（读 clc_classes 参考表）。"""
    return {c.letter: c.title for c in db.query(CLCClass).filter(CLCClass.level == 1).all()}


def _class_key(letter: str | None, labels: dict[str, str]) -> tuple[str, str]:
    """分类首字母 → (分组键, 类名)；非字母归「(未分类)」。"""
    letter = (letter or "").strip()[:1].upper()
    if not letter.isalpha():
        return UNCLASSIFIED, UNCLASSIFIED
    return letter, labels.get(letter, letter)


def build_assessment(db: Session, year: int,
                     library_id: int | None = None) -> dict:
    """计算评估报表全量指标。

    `year` 为统计年度；`library_id` 为空时汇总全馆。返回结构见模块文档与
    `docs/backend-assessment-report.md` 的接口契约说明。
    """
    start, end = _year_window(year)

    # --- 存量口径 -----------------------------------------------------------
    stock_copies = int(db.execute(
        select(func.count()).select_from(HoldingORM)
        .where(HoldingORM.status == STATUS_AVAILABLE,
               *[HoldingORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)
    active_readers = int(db.execute(
        select(func.count()).select_from(ReaderORM)
        .where(ReaderORM.status != READER_INACTIVE,
               *[ReaderORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)
    titles = int(db.execute(
        select(func.count()).select_from(RecordORM)
        .where(*[RecordORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)

    # --- 年度流量口径 ---------------------------------------------------------
    new_copies_year = int(db.execute(
        select(func.count()).select_from(HoldingORM)
        .where(HoldingORM.acquired_at >= start, HoldingORM.acquired_at < end,
               *[HoldingORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)

    loans_year = int(db.execute(
        select(func.count()).select_from(LoanORM)
        .where(LoanORM.loaned_at >= start, LoanORM.loaned_at < end,
               *[LoanORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)
    borrowers_year = int(db.execute(
        select(func.count(func.distinct(LoanORM.reader_id))).select_from(LoanORM)
        .where(LoanORM.loaned_at >= start, LoanORM.loaned_at < end,
               *[LoanORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)

    withdrawn_year = int(db.execute(
        select(func.count()).select_from(HoldingORM)
        .where(HoldingORM.status == STATUS_WITHDRAWN,
               HoldingORM.withdrawn_at >= start, HoldingORM.withdrawn_at < end,
               *[HoldingORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)
    lost_year = int(db.execute(
        select(func.count()).select_from(HoldingORM)
        .where(HoldingORM.status == STATUS_LOST,
               HoldingORM.withdrawn_at >= start, HoldingORM.withdrawn_at < end,
               *[HoldingORM.library_id == library_id] if library_id else [])
    ).scalar() or 0)

    # --- 派生指标 -------------------------------------------------------------
    # 年初馆藏 ≈ 当前在架 + 本年剔旧 + 本年遗失 − 本年新增：年内入藏的册不在年初存量里，
    # 不减去会让年初基数虚高、剔旧率偏低。下限 0 防负数。
    stock_begin_approx = max(0, stock_copies + withdrawn_year
                             + lost_year - new_copies_year)

    def metric(key: str, label: str, unit: str, value,
               numerator: dict, denominator: dict) -> dict:
        return {"label": label, "value": value, "unit": unit,
                "numerator": numerator, "denominator": denominator,
                "definition": DEFINITIONS[key]}

    metrics = {
        "copies_per_reader": metric(
            "copies_per_reader", "生均藏书量", "册/人",
            _ratio(stock_copies, active_readers),
            {"stock_copies": stock_copies},
            {"active_readers": active_readers}),
        "new_copies_year": metric(
            "new_copies_year", "年度新增", "册",
            new_copies_year,
            {"new_copies_year": new_copies_year}, {}),
        "circulation_rate": metric(
            "circulation_rate", "流通率", "册次/册",
            _ratio(loans_year, stock_copies),
            {"loans_year": loans_year},
            {"stock_copies": stock_copies}),
        "reader_borrow_rate": metric(
            "reader_borrow_rate", "读者借阅率", "比例",
            _ratio(borrowers_year, active_readers, ndigits=4),
            {"borrowers_year": borrowers_year},
            {"active_readers": active_readers}),
        "copies_per_reader_loan": metric(
            "copies_per_reader_loan", "人均借阅册次（参考）", "册次/人",
            _ratio(loans_year, active_readers),
            {"loans_year": loans_year},
            {"active_readers": active_readers}),
        "withdrawal_rate": metric(
            "withdrawal_rate", "剔旧率", "比例",
            _ratio(withdrawn_year, stock_begin_approx, ndigits=4),
            {"withdrawn_year": withdrawn_year},
            {"stock_begin_approx": stock_begin_approx}),
    }

    class_share = _class_share(db, library_id, stock_copies)

    return {
        "year": year,
        "library_id": library_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "counts": {
            "stock_copies": stock_copies,
            "active_readers": active_readers,
            "titles": titles,
            "new_copies_year": new_copies_year,
            "loans_year": loans_year,
            "borrowers_year": borrowers_year,
            "withdrawn_year": withdrawn_year,
            "lost_year": lost_year,
            "stock_begin_approx": stock_begin_approx,
        },
        "metrics": metrics,
        "class_share": class_share,
        "definitions": dict(DEFINITIONS),
    }


def _class_share(db: Session, library_id: int | None, stock_copies: int) -> dict:
    """在架馆藏按中图法一级大类归并的册数/种数/占比。"""
    letter = func.upper(func.left(func.btrim(func.coalesce(RecordORM.class_no, "")), 1))
    stmt = (select(letter.label("k"),
                   func.count(func.distinct(RecordORM.id)).label("titles"),
                   func.count(HoldingORM.id).label("copies"))
            .select_from(HoldingORM)
            .join(RecordORM, HoldingORM.record_id == RecordORM.id)
            .where(HoldingORM.status == STATUS_AVAILABLE)
            .group_by(letter))
    if library_id:
        stmt = stmt.where(HoldingORM.library_id == library_id)

    labels = _class_labels(db)
    groups: dict[str, dict] = {}
    for raw, titles, copies in db.execute(stmt):
        key, label = _class_key(raw, labels)
        g = groups.setdefault(key, {"key": key, "label": label,
                                    "titles": 0, "copies": 0})
        g["titles"] += int(titles)
        g["copies"] += int(copies)

    rows = sorted(groups.values(), key=lambda x: (-x["copies"], x["key"]))
    for r in rows:
        r["percent"] = round(r["copies"] * 100 / stock_copies, 1) if stock_copies else 0.0
    return {"total_copies": stock_copies, "rows": rows}
