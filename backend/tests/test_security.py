# -*- coding: utf-8 -*-
"""安全基线回归：响应头 / 缓存 / CORS / 请求体上限 / 上传预检。

对应执行方案 4.3（接口安全）与 SECURITY_REPORT.md 的验收项。
"""
from __future__ import annotations

import io
import uuid

from fastapi.testclient import TestClient

from app.services import auth as svc
from conftest import make_library


def _client() -> TestClient:
    from app.main import create_app
    return TestClient(create_app())


def _admin_token(db) -> str:
    admin = svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    return svc.create_session(db, admin)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_security_headers_present_on_public_and_error_responses(db):
    _admin_token(db)   # 开启登录态，让匿名访问受保护接口得到 401
    client = _client()
    for response in (client.get("/api/health"), client.get("/api/records")):
        h = response.headers
        assert h.get("X-Content-Type-Options") == "nosniff"
        assert h.get("X-Frame-Options") == "DENY"
        assert h.get("Referrer-Policy") == "no-referrer"
        csp = h.get("Content-Security-Policy", "")
        assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
        assert "camera=()" in h.get("Permissions-Policy", "")
        assert h.get("Cross-Origin-Opener-Policy") == "same-origin"
        assert h.get("X-Permitted-Cross-Domain-Policies") == "none"
        assert h.get("X-Request-Id")
        # 纯 HTTP 请求不下发 HSTS（否则局域网部署会被浏览器强制升级 https）
        assert "Strict-Transport-Security" not in h
    assert client.get("/api/records").status_code == 401


def test_api_responses_are_no_store_and_request_id_is_echoed(db):
    token = _admin_token(db)
    client = _client()
    r = client.get("/api/auth/me", headers={**_auth(token), "X-Request-Id": "rid-security-test"})
    assert r.status_code == 200
    assert r.headers.get("Cache-Control") == "no-store"
    assert r.headers.get("X-Request-Id") == "rid-security-test"


def test_hsts_only_for_https_or_proxied_https(db):
    _admin_token(db)
    client = _client()
    r = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert "Strict-Transport-Security" in r.headers
    r = client.get("/api/health")
    assert "Strict-Transport-Security" not in r.headers


def test_default_cors_allows_loopback_only(db):
    _admin_token(db)
    client = _client()
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    r = client.get("/api/health", headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_json_body_limit_returns_413(db):
    client = _client()
    big = '{"username":"x","password":"' + "a" * 1_100_000 + '"}'
    r = client.post("/api/auth/login", content=big,
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert "过大" in r.json()["detail"]


def test_xlsx_upload_rejects_corrupt_and_wrong_extension(db):
    token = _admin_token(db)
    lib = make_library(db, "上传校验库")
    db.commit()
    client = _client()
    headers = _auth(token)

    r = client.post("/api/readers/import", headers=headers,
                    files={"file": ("fake.xlsx", b"this is not a zip", "application/octet-stream")},
                    data={"library_id": str(lib.id)})
    assert r.status_code == 400
    assert "不是有效的 .xlsx" in r.json()["detail"]

    r = client.post("/api/readers/import", headers=headers,
                    files={"file": ("readers.txt", b"a,b", "text/plain")},
                    data={"library_id": str(lib.id)})
    assert r.status_code == 400
    assert ".xlsx" in r.json()["detail"]

    # 0 字节文件同样拦在解析前
    r = client.post("/api/readers/import", headers=headers,
                    files={"file": ("empty.xlsx", b"", "application/octet-stream")},
                    data={"library_id": str(lib.id)})
    assert r.status_code == 400


def test_valid_xlsx_reader_import_still_works(db):
    token = _admin_token(db)
    lib = make_library(db, "上传校验通过库")
    db.commit()
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["借书证号", "姓名"])
    ws.append([f"S{uuid.uuid4().hex[:6]}", "上传回归读者"])
    buf = io.BytesIO()
    wb.save(buf)
    r = _client().post("/api/readers/import", headers=_auth(token),
                       files={"file": ("readers.xlsx", buf.getvalue(),
                                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                       data={"library_id": str(lib.id)})
    assert r.status_code == 200, r.text
    assert r.json().get("created") == 1


def test_iso_preview_rejects_empty_upload(db):
    token = _admin_token(db)
    r = _client().post("/api/import/iso/preview", headers=_auth(token),
                       files={"file": ("empty.iso", b"", "application/octet-stream")})
    assert r.status_code == 400
    assert "空" in r.json()["detail"]


def test_password_hash_is_never_exposed_via_user_listing(db):
    token = _admin_token(db)
    client = _client()
    r = client.get("/api/users", headers=_auth(token))
    assert r.status_code == 200
    body = r.text
    assert "password_hash" not in body and "scrypt" not in body.lower()