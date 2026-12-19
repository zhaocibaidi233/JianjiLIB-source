# -*- coding: utf-8 -*-
"""本机启动器维护接口：AuthMiddleware 放行 + _launcher_local 判据。

背景：启动器「升级数据库」按钮调 `POST /api/maintenance/upgrade-schema`，它没有
登录会话，只带 `X-Launcher-Local: 1` 头。路由层 `_require_admin_or_launcher`
本来就会认它，但 AuthMiddleware 先跑身份解析 → 直接 401（现场日志实测）。
这里锁住「回环 + 头 + 非局域网模式」三个条件下的放行，防止再退化。
"""
from __future__ import annotations

import asyncio
import json

from starlette.requests import Request
from starlette.responses import JSONResponse

from app.api.maintenance import _launcher_local
from app.main import AuthMiddleware


def _maint_scope(host: str = "127.0.0.1", with_header: bool = True) -> dict:
    headers = [(b"x-launcher-local", b"1")] if with_header else []
    return {"type": "http", "method": "POST",
            "path": "/api/maintenance/upgrade-schema",
            "headers": headers, "client": (host, 12345)}


def _call_next(_request):
    async def inner(_request):
        return JSONResponse({"ok": True}, status_code=200)
    return inner(_request)


def test_launcher_local_predicate(monkeypatch):
    """回环 + 头 + 非局域网模式才认；缺一不可。"""
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    assert _launcher_local(Request(_maint_scope())) is True
    assert _launcher_local(Request(_maint_scope(with_header=False))) is False
    assert _launcher_local(Request(_maint_scope(host="192.168.1.5"))) is False
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: True)
    assert _launcher_local(Request(_maint_scope())) is False


def test_launcher_local_passes_auth_middleware(monkeypatch):
    """带启动器头的回环维护请求不再被 AuthMiddleware 401 拦下。"""
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    # 放行分支走 _tracked → 成功后会 flush oplog；测试里把落库那步短路掉
    monkeypatch.setattr(AuthMiddleware, "_flush_oplog",
                        staticmethod(lambda request: None))
    request = Request(_maint_scope())
    mw = AuthMiddleware(object())
    response = asyncio.run(mw.dispatch(request, _call_next))
    assert response.status_code == 200
    body = json.loads(response.body.decode("utf-8"))
    assert body["ok"] is True