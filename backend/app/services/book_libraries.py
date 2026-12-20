# -*- coding: utf-8 -*-
"""图书库解析（默认库回落）。

## 为什么在 services 层

`services/batch.py` 的 ISO 导入要解析落点库，原先反向 import
`api/book_libraries.py` —— 分层倒挂（`services → api`）。搬到这儿之后
`api → services` 单向，导入逻辑可以脱离 FastAPI 单独复用与测试。

## 错误类型

这里抛 `ValueError` 而不是 `HTTPException`：**services 层不该知道 HTTP**。
API 层负责把 `ValueError` 翻译成 404/400（见 `api/book_libraries.py`）。
"""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import BookLibrary

#: 没有指定库、库里也一个都没有时自动建的名字
DEFAULT_LIBRARY_NAME = "默认图书库"


def get_or_create_default(db: Session) -> BookLibrary:
    """取第一个图书库；一个都没有就建一个（**会 commit**）。"""
    lib = db.query(BookLibrary).order_by(BookLibrary.id).first()
    if lib is None:
        lib = BookLibrary(name=DEFAULT_LIBRARY_NAME, note="系统自动创建")
        db.add(lib)
        db.commit()
        db.refresh(lib)
    return lib


def resolve_library(db: Session, library_id: int | None) -> BookLibrary:
    """请求未指定库时落到默认库；指定的库不存在 → `ValueError`。"""
    if library_id:
        lib = db.get(BookLibrary, library_id)
        if lib is None:
            raise ValueError(f"图书库不存在：{library_id}")
        return lib
    return get_or_create_default(db)


def create_library(db: Session, name: str, note: str | None = None,
                   barcode_digits=None) -> BookLibrary:
    """新建图书库（不 commit；由调用方与导入/接口事务一起提交）。

    `barcode_digits` 传了则同时写入该库的条码位数覆盖设置；不传则沿用全局默认。
    名称非法/重复抛 `ValueError`，由 API 层按 400/409 返回。
    """
    clean = (name or "").strip()
    if not clean:
        raise ValueError("名称不能为空")
    if db.query(BookLibrary).filter(BookLibrary.name == clean).first():
        raise ValueError(f"同名图书库已存在：{clean}")
    lib = BookLibrary(name=clean, note=note)
    db.add(lib)
    db.flush()
    if barcode_digits is not None:
        from .barcode_settings import set_library_barcode_digits
        set_library_barcode_digits(db, lib.id, barcode_digits)
    return lib


def apply_import_library(db: Session, library_id: int | None,
                         new_library_name: str | None = None,
                         barcode_digits_raw=None) -> BookLibrary:
    """导入落点解析：支持在导入时直接新建图书库 / 快捷设置目标库条码位数。

    - `new_library_name` 非空 → 新建图书库（带 `barcode_digits` 覆盖设置）；
    - 否则解析已有库（缺省回落默认库），传了 `barcode_digits_raw` 就更新该库设置；
    - 仅导入图书库时调用；调用方负责提交事务。
    """
    from .barcode_settings import parse_barcode_digits_param, set_library_barcode_digits
    digits = parse_barcode_digits_param(barcode_digits_raw)
    name = (new_library_name or "").strip()
    if name:
        return create_library(db, name, barcode_digits=digits)
    lib = resolve_library(db, library_id)
    if digits is not None:
        set_library_barcode_digits(db, lib.id, digits)
    return lib


def discard_new_library(db: Session, library_id: int | None) -> bool:
    """导入完全失败（0 条入库）时回收本次新建的空图书库。**不 commit**。

    只删除**确实没有任何书目/馆藏/读者**的库，并顺带清理 `lib{id}|...` 的
    设置与书次号/条码计数器，避免留下空库挡路（同名重试会 409）或脏配置。
    若期间已有并发写入，则返回 False 原样保留，绝不误删数据。
    """
    if not library_id:
        return False
    from ..models import CallNoCounter, Setting
    lib = db.get(BookLibrary, int(library_id))
    if lib is None:
        return False
    if blocking_dependents(db, lib.id):
        return False
    prefix = f"lib{lib.id}|"
    db.query(Setting).filter(Setting.key.like(f"{prefix}%")).delete(synchronize_session=False)
    db.query(CallNoCounter).filter(CallNoCounter.class_no.like(f"{prefix}%")).delete(
        synchronize_session=False)
    db.delete(lib)
    db.flush()
    return True


def blocking_dependents(db: Session, library_id: int) -> list[tuple[str, int]]:
    """删库前仍存在从属数据的表清单：`(中文标签, 条数)`，空列表 = 可删。

    覆盖书目/馆藏/读者/借阅/预约/盘点/推荐位/荐购/座位/整班借阅/转库全部
    从属表；只查记录存在性，不做级联删除——级联策略见 B2b 报告，本层先按
    "有从属就拒删" 的最保守口径写。
    """
    from ..models import (AcquisitionRequestORM, ClassLoanORM, HoldingORM,
                          InventoryScanORM, InventorySessionORM, LoanORM,
                          LibraryTransfer, ReaderORM, RecordORM, RecommendationORM,
                          ReservationORM, SeatArea, SeatBooking)
    lib = int(library_id)
    checks: list[tuple[object, object, str]] = [
        (RecordORM, RecordORM.library_id == lib, "书目记录"),
        (HoldingORM, HoldingORM.library_id == lib, "馆藏册"),
        (ReaderORM, ReaderORM.library_id == lib, "读者档案"),
        (LoanORM, LoanORM.library_id == lib, "流通借阅记录"),
        (ReservationORM, ReservationORM.library_id == lib, "预约记录"),
        (InventorySessionORM, InventorySessionORM.library_id == lib, "盘点会话"),
        (InventoryScanORM, InventoryScanORM.library_id == lib, "盘点扫描"),
        (RecommendationORM, RecommendationORM.library_id == lib, "推荐位"),
        (AcquisitionRequestORM, AcquisitionRequestORM.library_id == lib, "荐购申请"),
        (SeatArea, SeatArea.library_id == lib, "座位区域"),
        (SeatBooking, SeatBooking.library_id == lib, "座位预约"),
        (ClassLoanORM, ClassLoanORM.library_id == lib, "整班借阅单"),
        (LibraryTransfer,
         or_(LibraryTransfer.from_library_id == lib,
             LibraryTransfer.to_library_id == lib), "转库单"),
    ]
    blocked: list[tuple[str, int]] = []
    for model, cond, label in checks:
        n = db.execute(select(func.count()).select_from(model).where(cond)).scalar() or 0
        if n:
            blocked.append((label, int(n)))
    return blocked
