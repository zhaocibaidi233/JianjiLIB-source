from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (Date, DateTime, ForeignKey, Index, Integer, String,
                        Text, func, text)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base

#: 整班借阅单状态
CLASS_LOAN_ACTIVE = "ACTIVE"
CLASS_LOAN_RETURNED = "RETURNED"
CLASS_LOAN_STATUSES = (CLASS_LOAN_ACTIVE, CLASS_LOAN_RETURNED)

#: 册明细状态
ITEM_ACTIVE = "ACTIVE"
ITEM_RETURNED = "RETURNED"
ITEM_LOST = "LOST"
ITEM_STATUSES = (ITEM_ACTIVE, ITEM_RETURNED, ITEM_LOST)


class ClassLoanORM(Base):
    """整班借阅单（班级图书角）：一次扫一摞、挂在班级名下、整班归还。

    与个人借阅（`loans` 表）平行的一套台账：借阅单按班级/图书角登记，
    册明细挂在单上；个人外借仍走 `loans`，两套互不抢占。
    """
    __tablename__ = "class_loans"
    __table_args__ = (
        Index("ix_class_loans_library_id", "library_id"),
        Index("ix_class_loans_library_status", "library_id", "status"),
        Index("ix_class_loans_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    library_id: Mapped[int] = mapped_column(
        ForeignKey("book_libraries.id", name="fk_class_loans_library_id_book_libraries"),
        index=True)
    class_name: Mapped[str] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), default=CLASS_LOAN_ACTIVE, index=True)
    due_on: Mapped[date] = mapped_column(Date)
    loaned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    returned_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.clock_timestamp())


class ClassLoanItemORM(Base):
    """整班借阅单册明细。

    `holding_id` / `record_id` 不加外键（与 `loans` 同一口径：台账要活过馆藏、
    记录被删除的那一天）；条码、题名、索书号落快照，单据可独立读懂。
    """
    __tablename__ = "class_loan_items"
    __table_args__ = (
        Index("ix_class_loan_items_class_loan_id", "class_loan_id"),
        Index("ix_class_loan_items_holding_id", "holding_id"),
        Index("ix_class_loan_items_status", "status"),
        # 同一册同时只能出现在一张在借整班单里（部分唯一索引，与 loans 同名口径）。
        Index("uq_class_loan_items_active_holding", "holding_id", unique=True,
              postgresql_where=text("status = 'ACTIVE'")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    class_loan_id: Mapped[int] = mapped_column(
        ForeignKey("class_loans.id", ondelete="CASCADE"), index=True)
    holding_id: Mapped[int] = mapped_column(Integer, index=True)
    record_id: Mapped[int] = mapped_column(Integer)
    barcode: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str | None] = mapped_column(Text)
    call_no: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default=ITEM_ACTIVE, index=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
