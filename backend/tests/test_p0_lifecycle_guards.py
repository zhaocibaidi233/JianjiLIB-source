# -*- coding: utf-8 -*-
"""B3 P0：生命周期守卫回归——删库 / 删角色 / 匿名化 / 座位封禁窗口。

覆盖：
- 有从属数据（书目/馆藏/读者/借阅/预约/座位/整班/转库）的图书库拒删；
- 空图书库可删；
- 仍绑定 Agent 凭据的角色拒删；
- 未结清罚款/赔偿、进行中座位预约的读者拒匿名化；
- 座位爽约封禁只统计封禁窗口内的记录，旧爽约不终身累计。
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.api import book_libraries as lib_api
from app.api import users as users_api
from app.models import (AgentToken, FINE_UNPAID, LOAN_RETURNED, LoanORM,
                        READER_INACTIVE, Role, Seat, SeatArea, SeatBooking,
                        SEAT_BOOKED, SEAT_NO_SHOW)
from app.services import reader_privacy, seats
from conftest import make_library, make_reader, make_record


def test_delete_library_refused_with_dependent_data(db):
    make_library(db, "陪库")  # 保证图书库总数 > 1，不撞「至少保留一个图书库」守卫
    lib = make_library(db, "有数据待删库")
    make_reader(db, lib.id, card_no="DG0001", name="待删读者")
    make_record(db, lib.id, title="待删书目", barcode="DG00001")
    db.commit()

    with pytest.raises(HTTPException) as exc:
        lib_api.delete_library(lib.id, db=db)
    assert exc.value.status_code == 400
    assert "从属数据" in str(exc.value.detail)


def test_delete_empty_library_succeeds(db):
    make_library(db, "保留库")
    db.commit()
    empty = make_library(db, "空待删库")
    db.commit()

    result = lib_api.delete_library(empty.id, db=db)
    assert result == {"deleted": empty.id}
    from app.models import BookLibrary
    assert db.get(BookLibrary, empty.id) is None


def test_delete_role_refused_with_bound_agent_token(db):
    role = Role(name="bounded-role", title="绑定角色", permissions={}, builtin=False)
    db.add(role)
    db.flush()
    db.add(AgentToken(
        name="绑定凭据", token_hash="hash-bound-role", prefix="cat-abcdef1",
        role_id=role.id))
    db.commit()

    with pytest.raises(HTTPException) as exc:
        users_api.delete_role(role.id, db=db)
    assert exc.value.status_code == 400
    assert "Agent 凭据" in str(exc.value.detail)


def test_anonymize_blocked_by_unpaid_fine(db):
    lib = make_library(db, "罚款待清库")
    reader = make_reader(db, lib.id, card_no="AN0001", name="待匿名读者")
    reader.status = READER_INACTIVE
    _, holding = make_record(db, lib.id, title="罚款书目", barcode="AN00001")
    db.add(LoanORM(
        library_id=lib.id, holding_id=holding.id, record_id=holding.record_id,
        reader_id=reader.id, barcode=holding.barcode, title="罚款书目",
        reader_card_no=reader.card_no, reader_name=reader.name,
        loaned_at=datetime.now(timezone.utc) - timedelta(days=20),
        due_on=date.today() - timedelta(days=10), status=LOAN_RETURNED,
        fine_status=FINE_UNPAID))
    db.commit()

    with pytest.raises(ValueError, match="罚款"):
        reader_privacy.anonymize_reader(db, reader)


def test_anonymize_blocked_by_active_seat_booking(db):
    lib = make_library(db, "座位待清库")
    reader = make_reader(db, lib.id, card_no="AN0002", name="座位待匿名读者")
    reader.status = READER_INACTIVE
    area = SeatArea(library_id=lib.id, name="阅览室",
                    open_time=time(8, 0), close_time=time(20, 0))
    db.add(area)
    db.flush()
    seat = Seat(area_id=area.id, code="A1", row=1, col=1)
    db.add(seat)
    db.flush()
    db.add(SeatBooking(
        library_id=lib.id, seat_id=seat.id, reader_id=reader.id,
        booking_date=date.today(), start_time=time(9, 0), end_time=time(11, 0),
        status=SEAT_BOOKED))
    db.commit()

    with pytest.raises(ValueError, match="座位预约"):
        reader_privacy.anonymize_reader(db, reader)


def test_seat_ban_counts_only_window_recent_no_shows(db):
    lib = make_library(db, "座位封禁窗口库")
    reader = make_reader(db, lib.id, card_no="SB0001", name="爽约读者")
    area = SeatArea(library_id=lib.id, name="阅览室",
                    open_time=time(8, 0), close_time=time(20, 0))
    db.add(area)
    db.flush()
    seat = Seat(area_id=area.id, code="B1", row=1, col=1)
    db.add(seat)
    db.flush()

    old_day = date.today() - timedelta(days=seats.NO_SHOW_BAN_DAYS + 3)
    for i in range(3):
        db.add(SeatBooking(
            library_id=lib.id, seat_id=seat.id, reader_id=reader.id,
            booking_date=old_day, start_time=time(9, 0), end_time=time(11, 0),
            status=SEAT_NO_SHOW))
    db.commit()

    # 窗口外的 3 次爽约不再计入 → 未封禁
    ban = seats.reader_ban(db, reader.id)
    assert ban["banned"] is False
    assert ban["no_show_count"] == 0

    recent_day = date.today() - timedelta(days=1)
    for i in range(3):
        db.add(SeatBooking(
            library_id=lib.id, seat_id=seat.id, reader_id=reader.id,
            booking_date=recent_day, start_time=time(9, 0), end_time=time(11, 0),
            status=SEAT_NO_SHOW))
    db.commit()

    ban = seats.reader_ban(db, reader.id)
    assert ban["banned"] is True
    assert ban["no_show_count"] == seats.NO_SHOW_LIMIT
