# -*- coding: utf-8 -*-
"""中间件集成回归（阶段 6：先写集成测试，再拆 main.py）。

验证拆分到 app/factory.py 后，原有中间件顺序、响应头、校验错误结构与未捕获异常
统一出口均保持原契约。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.services import auth as svc


def _client(**kw) -> TestClient:
    from app.main import create_app
    return TestClient(create_app(), **kw)


def test_unauthorized_keeps_security_headers_and_request_id(db):
    admin = svc.seed_first_admin(db, username="admin", password="StrongPass123!")
    svc.create_session(db, admin)
    client = _client()
    r = client.get("/api/records", headers={"X-Request-Id": "rid-mw-401"})
    assert r.status_code == 401
    assert r.headers.get("X-Request-Id") == "rid-mw-401"
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Cache-Control") == "no-store"


def test_validation_error_keeps_detail_list_shape(db):
    client = _client()
    r = client.post("/api/auth/login", json={})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail
    assert any("username" in ".".join(str(x) for x in item.get("loc", [])) for item in detail if isinstance(item, dict))


def test_unhandled_exception_returns_unified_500_json(monkeypatch):
    from app.core import config as core_config
    from app.main import create_app

    # 本地若已构建 frontend/dist，create_app 会把 SPA 兜底挂到 "/"；再 add_api_route
    # 追加的测试路由排在挂载之后会被它吞掉（返回 index.html 200）。这里关掉静态托管，
    # 让测试只考察未捕获异常的统一 500 出口，与是否 build 过前端无关。
    monkeypatch.setattr(core_config.get_settings(), "serve_static", False)
    app = create_app()

    async def boom():
        raise RuntimeError("boom-secret-detail")

    app.add_api_route("/__test_boom", boom, methods=["GET"])
    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/__test_boom", headers={"X-Request-Id": "rid-mw-500"})
    assert r.status_code == 500
    body = r.json()
    assert body["detail"] == "服务器内部错误，请稍后重试"
    assert "boom-secret-detail" not in r.text
    assert body["request_id"] == "rid-mw-500"
    assert r.headers.get("X-Request-Id") == "rid-mw-500"