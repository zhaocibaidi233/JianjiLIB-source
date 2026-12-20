# -*- coding: utf-8 -*-
"""B2b 定向回归：书目 / 馆藏状态机 + 契约边界。

覆盖：
- 纯英文题名 / 作者检索走 title_norm/author_norm（不再只查拼音首字母列）；
- 批量改地点拦非在架册、按实际改到数返回，ids 去重；
- 已注销 / 已遗失册禁止物理删除；
- 分类号超宽、定价溢出在 API 层兜底 400；
- 书目改架位只覆盖在架册，非在架册历史快照不动。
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


def _make_library(client: TestClient, headers: dict, name: str) -> int:
    r = client.post("/api/book-libraries", json={"name": name}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _make_record(client: TestClient, headers: dict, lib_id: int,
                 fields: list, barcodes: list[str] | None = None,
                 shelf_no: str | None = None) -> dict:
    payload = {"library_id": lib_id, "fields": fields,
               "barcodes": barcodes or [], "force": True}
    if shelf_no is not None:
        payload["shelf_no"] = shelf_no
    r = client.post("/api/records", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    rec = r.json()
    h = client.get(f"/api/records/{rec['id']}/holdings", headers=headers).json()
    rec["holdings"] = h.get("holdings", []) if isinstance(h, dict) else h
    return rec


def test_english_title_and_author_search(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 检索库")
    fields = [
        {"tag": "200", "sf": [["a", "Python Programming"], ["f", "Mark Lutz"]]},
        {"tag": "690", "sf": [["a", "TP311"]]},
    ]
    rec = _make_record(client, headers, lib_id, fields, barcodes=["2026001"])

    # 英文题名片段
    r = client.get("/api/records", params={"q": "Python"}, headers=headers)
    assert r.status_code == 200, r.text
    assert any(x["id"] == rec["id"] for x in r.json()["items"])

    # 英文作者片段（旧逻辑只查首字母列，作者命中不了）
    r = client.get("/api/records", params={"q": "Mark"}, headers=headers)
    assert r.status_code == 200, r.text
    assert any(x["id"] == rec["id"] for x in r.json()["items"])


def test_batch_location_blocks_non_available_and_reports_count(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 地点库")
    fields = [
        {"tag": "200", "sf": [["a", "地点测试书"]]},
        {"tag": "690", "sf": [["a", "I247"]]},
    ]
    rec = _make_record(client, headers, lib_id, fields, barcodes=["2026002"])
    holding_id = rec["holdings"][0]["id"]

    # 注销该册（非在架）
    r = client.post("/api/holdings/withdraw",
                    json={"ids": [holding_id], "reason": "剔旧破损"}, headers=headers)
    assert r.status_code == 200, r.text

    # 批量改地点：应被拦下，updated=0，failed 给出原因，不虚报传入条数
    r = client.post("/api/holdings/batch-location",
                    json={"ids": [holding_id], "location": "一楼新架"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["updated"] == 0
    assert body["failed"] and "非在架" in body["failed"][0]["reason"]


def test_batch_location_deduplicates_ids(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 去重库")
    fields = [
        {"tag": "200", "sf": [["a", "去重测试书"]]},
        {"tag": "690", "sf": [["a", "I247"]]},
    ]
    rec = _make_record(client, headers, lib_id, fields, barcodes=["2026003"])
    holding_id = rec["holdings"][0]["id"]

    r = client.post("/api/holdings/batch-location",
                    json={"ids": [holding_id, holding_id, holding_id],
                          "location": "二楼书库"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 1  # 重复 id 只算一册


def test_delete_holding_blocks_inactive(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 删除库")
    fields = [
        {"tag": "200", "sf": [["a", "删除测试书"]]},
        {"tag": "690", "sf": [["a", "I247"]]},
    ]
    rec = _make_record(client, headers, lib_id, fields, barcodes=["2026004"])
    holding_id = rec["holdings"][0]["id"]

    r = client.post("/api/holdings/withdraw",
                    json={"ids": [holding_id], "reason": "遗失"}, headers=headers)
    assert r.status_code == 200, r.text

    r = client.delete(f"/api/holdings/{holding_id}", headers=headers)
    assert r.status_code == 400, r.text
    assert "不能物理删除" in r.json()["detail"]


def test_long_class_no_rejected(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 边界库")
    fields = [
        {"tag": "200", "sf": [["a", "超宽分类号书"]]},
        {"tag": "690", "sf": [["a", "X" * 33]]},
    ]
    r = client.post("/api/records",
                    json={"library_id": lib_id, "fields": fields,
                          "barcodes": ["2026005"], "force": True},
                    headers=headers)
    assert r.status_code == 400, r.text
    assert "分类号" in r.json()["detail"]


def test_price_overflow_rejected(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 定价库")
    fields = [
        {"tag": "010", "sf": [["d", "99999999999.99"]]},
        {"tag": "200", "sf": [["a", "天价书"]]},
        {"tag": "690", "sf": [["a", "I247"]]},
    ]
    r = client.post("/api/records",
                    json={"library_id": lib_id, "fields": fields,
                          "barcodes": ["2026006"], "force": True},
                    headers=headers)
    assert r.status_code == 400, r.text
    assert "定价" in r.json()["detail"]


def test_shelf_update_only_touches_available(db):
    from app.main import create_app

    client = TestClient(create_app())
    headers = _login(client, db)
    lib_id = _make_library(client, headers, "B2b 架位库")
    fields = [
        {"tag": "200", "sf": [["a", "架位测试书"]]},
        {"tag": "690", "sf": [["a", "I247"]]},
    ]
    rec = _make_record(client, headers, lib_id, fields,
                       barcodes=["2026007"], shelf_no="旧架位")
    holding_id = rec["holdings"][0]["id"]

    r = client.post("/api/holdings/withdraw",
                    json={"ids": [holding_id], "reason": "剔旧"}, headers=headers)
    assert r.status_code == 200, r.text

    # 书目层改架位：非在架册的旧架位号是历史快照，不该被覆盖
    r = client.put(f"/api/records/{rec['id']}",
                   json={"fields": fields, "shelf_no": "新架位", "force": True},
                   headers=headers)
    assert r.status_code == 200, r.text

    from app.db import SessionLocal
    from app.models import HoldingORM

    s = SessionLocal()
    try:
        h = s.get(HoldingORM, holding_id)
        assert h.shelf_no == "旧架位"
    finally:
        s.close()
