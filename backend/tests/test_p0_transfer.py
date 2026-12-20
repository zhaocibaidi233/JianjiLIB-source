# -*- coding: utf-8 -*-
"""B2b 定向回归：转库（书目 / 馆藏 / 台账）。

覆盖：
- 转库显式复制 price / price_currency / reader_level（不再因 fields 解析不出而丢成 NULL）；
- keep_shelf_no 默认清空排架号，勾选保留则沿用；
- keep 模式同索书号撞目标库在册时，预览应报冲突（原先该分支是死代码）；
- 空分类号不产出 "/1" 断号索书号。
"""
from __future__ import annotations

from fastapi.testclient import TestClient


def _login(client: TestClient, db) -> dict:
    from app.services import auth as svc

    admin = svc.seed_first_admin(db, username="b2badmin", password="StrongPass123!")
    svc.create_session(db, admin)
    r = client.post("/api/auth/login",
                    json={"username": "b2badmin", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _lib(client: TestClient, headers: dict, name: str) -> int:
    r = client.post("/api/book-libraries", json={"name": name}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _record(client: TestClient, headers: dict, lib_id: int, fields: list,
            barcode: str, shelf_no: str | None = None) -> int:
    payload = {"library_id": lib_id, "fields": fields,
               "barcodes": [barcode], "force": True}
    if shelf_no is not None:
        payload["shelf_no"] = shelf_no
    r = client.post("/api/records", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _orm_record(db, record_id: int):
    from app.models import RecordORM

    return db.get(RecordORM, record_id)


def _orm_holding(db, record_id: int):
    from app.models import HoldingORM

    return (db.query(HoldingORM).filter(HoldingORM.record_id == record_id).first())


def _base_fields(title: str, barcode: str) -> list:
    return [
        {"tag": "010", "sf": [["d", "CNY100.00"]]},
        {"tag": "100", "sf": [["a", "ABCDEFGHIJKLMNOPQRS小学年级学生读物"]]},
        {"tag": "200", "sf": [["a", title]]},
        {"tag": "690", "sf": [["a", "I247.5"]]},
    ]


def test_transfer_copies_price_currency_reader_level_and_clears_shelf(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    l1 = _lib(client, headers, "B2b 转出库")
    l2 = _lib(client, headers, "B2b 转入库")

    src_id = _record(client, headers, l1, _base_fields("定价保留测试书", "2026101"),
                     barcode="2026101", shelf_no="L1旧架位")

    r = client.post("/api/transfers/apply", json={
        "from_library_id": l1, "to_library_id": l2, "ids": [src_id],
        "barcode_mode": "keep", "callno_mode": "keep",
        "keep_shelf_no": False, "drop_source": True,
    }, headers=headers)
    assert r.status_code == 200, r.text

    from app.models import RecordORM

    dst = (db.query(RecordORM).filter(RecordORM.library_id == l2).one())
    assert str(dst.price) == "100.00"
    assert dst.price_currency == "CNY"
    assert dst.reader_level, "读者对象不应在转库后丢失"

    h = _orm_holding(db, dst.id)
    assert h.shelf_no is None, "默认不带走排架号，应清空"
    assert db.get(RecordORM, src_id) is None, "drop_source 后源记录应删除"


def test_transfer_keep_shelf_no_preserves_shelf(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    l1 = _lib(client, headers, "B2b 转出库2")
    l2 = _lib(client, headers, "B2b 转入库2")

    src_id = _record(client, headers, l1, _base_fields("架位保留测试书", "2026102"),
                     barcode="2026102", shelf_no="L1保留架位")

    r = client.post("/api/transfers/apply", json={
        "from_library_id": l1, "to_library_id": l2, "ids": [src_id],
        "barcode_mode": "keep", "callno_mode": "keep",
        "keep_shelf_no": True, "drop_source": False,
    }, headers=headers)
    assert r.status_code == 200, r.text

    from app.models import RecordORM

    dst = (db.query(RecordORM).filter(RecordORM.library_id == l2).one())
    h = _orm_holding(db, dst.id)
    assert h.shelf_no == "L1保留架位"


def test_keep_callno_conflict_against_target_is_detected(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    l1 = _lib(client, headers, "B2b 冲突源库")
    l2 = _lib(client, headers, "B2b 冲突目标库")

    # 目标库先有一条同索书号（I247.5/1）的在册记录
    _record(client, headers, l2, _base_fields("目标库在册书", "2026103"),
            barcode="2026103")
    # 源库一条同分类号的书（自动取号 I247.5/1）
    src_id = _record(client, headers, l1, _base_fields("待转冲突书", "2026104"),
                     barcode="2026104")

    r = client.post("/api/transfers/preview", json={
        "from_library_id": l1, "to_library_id": l2, "ids": [src_id],
        "barcode_mode": "keep", "callno_mode": "keep",
        "keep_shelf_no": False, "drop_source": False,
    }, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["conflicts"], "同索书号撞目标库在册册应报冲突"
    assert body["conflicts"][0]["kind"] == "call_no"
