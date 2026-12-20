# -*- coding: utf-8 -*-
"""B3 P0：门户登录 / 改密 / 远程借还 / 套录源口令掩码的安全口径回归。

覆盖：
- 证号不存在与口令错误返回同一 401 文案（不做账号枚举）；
- 跨库同号且口令都通过时抛 LIBRARY_REQUIRED（结构化 400）；
- 新口令不得与借书证号相同；
- 远程自助借/还默认关闭，未开放时 403（PORTAL_REMOTE_LOAN_DISABLED）；
- 套录源掩码复用要求连接目标（host/port/user）未变，变更后必须重填口令。
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.api import portal as portal_api
from app.api import sources as sources_api
from app.models import Setting, SourceORM
from app.services import portal_auth
from conftest import make_library, make_reader, make_record


def _provision(db, reader, password: str = "Portal123!"):
    portal_auth.provision_account(db, reader, password)
    db.commit()


def _enable_remote_loan(db):
    row = db.get(Setting, "portal")
    if row is None:
        db.add(Setting(key="portal", value={"remote_self_loan": True}))
    else:
        row.value = {**(row.value or {}), "remote_self_loan": True}
    db.commit()


def test_login_unknown_card_and_wrong_password_are_uniform(db):
    lib = make_library(db, "门户安全库")
    reader = make_reader(db, lib.id, card_no="PS0001", name="门户读者")
    _provision(db, reader)

    with pytest.raises(PermissionError) as wrong:
        portal_auth.login(db, "PS0001", "wrong-password", library_id=lib.id)
    with pytest.raises(PermissionError) as unknown:
        portal_auth.login(db, "NO-SUCH-CARD", "whatever", library_id=lib.id)

    assert str(wrong.value) == str(unknown.value) == "借书证号或密码不正确"


def test_login_ambiguous_cross_library_raises_library_required(db):
    lib1 = make_library(db, "门户安全库甲")
    lib2 = make_library(db, "门户安全库乙")
    r1 = make_reader(db, lib1.id, card_no="DUP001", name="甲读者")
    r2 = make_reader(db, lib2.id, card_no="DUP001", name="乙读者")
    _provision(db, r1, "Shared123!")
    _provision(db, r2, "Shared123!")

    with pytest.raises(portal_auth.LibraryRequired):
        portal_auth.login(db, "DUP001", "Shared123!")


def test_change_password_rejects_card_number_as_new_password(db):
    lib = make_library(db, "门户改密库")
    reader = make_reader(db, lib.id, card_no="PC000123", name="改密读者")
    _provision(db, reader, "Portal123!")

    with pytest.raises(ValueError, match="借书证号"):
        portal_auth.change_password(db, reader, "Portal123!", "PC000123")


def test_remote_loan_is_disabled_by_default(db):
    lib = make_library(db, "远程借还关闭库")
    reader = make_reader(db, lib.id, card_no="RL0001", name="远程读者")
    _, holding = make_record(db, lib.id, title="远程书目", barcode="RL00001")
    db.commit()

    with pytest.raises(HTTPException) as exc:
        portal_api.portal_borrow(
            portal_api.PortalBarcodeIn(barcode=holding.barcode),
            reader=reader, db=db)
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "PORTAL_REMOTE_LOAN_DISABLED"


def test_remote_return_is_disabled_by_default(db):
    lib = make_library(db, "远程归还关闭库")
    reader = make_reader(db, lib.id, card_no="RR0001", name="远程还书读者")
    _, holding = make_record(db, lib.id, title="归还书目", barcode="RR00001")
    db.commit()

    with pytest.raises(HTTPException) as exc:
        portal_api.portal_return(
            portal_api.PortalBarcodeIn(barcode=holding.barcode),
            reader=reader, db=db)
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "PORTAL_REMOTE_LOAN_DISABLED"


def test_mask_reuse_refuses_changed_target(db):
    orm = SourceORM(
        name="掩码守卫源", type="z3950",
        config={"host": "old.example.com", "port": 2100, "user": "catalog",
                "password": "secret123", "database": "bibdb", "extra": {}})
    db.add(orm)
    db.commit()

    payload = sources_api.SourceIn(
        name="掩码守卫源", type="z3950", host="new.example.com", port=2100,
        user="catalog", password=sources_api.PASSWORD_MASK)
    with pytest.raises(HTTPException) as exc:
        sources_api.update_source(orm.id, payload, db=db)
    assert exc.value.status_code == 400
    assert "重新填写口令" in str(exc.value.detail)
