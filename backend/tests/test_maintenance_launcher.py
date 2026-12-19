# -*- coding: utf-8 -*-
"""本机启动器维护接口：AuthMiddleware 放行 + _launcher_local 判据。

背景：启动器「升级数据库」按钮调 `POST /api/maintenance/upgrade-schema`，它没有
登录会话。路由层 `_require_admin_or_launcher` 认启动器，但 AuthMiddleware 先跑
身份解析 → 直接 401（现场日志实测）。

放行判据（缺一不可，见 api/maintenance.py::_launcher_local）：
非局域网模式 + `X-Launcher-Local: 1` + `X-Launcher-Token`（与启动器注入后端的
`JIANJI_LAUNCHER_TOKEN` 一致）+ 回环地址（ipaddress 口径）+ 无反向代理转发头。
这里锁住这些条件，防止再退化，也防止本机反代拓扑下被 LAN 伪造静态头直达升级接口。
"""
from __future__ import annotations

import asyncio
import json

from starlette.requests import Request
from starlette.responses import JSONResponse

from app.api.maintenance import _launcher_local
from app.main import AuthMiddleware

TOKEN = "test-launcher-token-0123456789abcdef"


def _maint_scope(
    host: str = "127.0.0.1",
    with_header: bool = True,
    token: str | None = TOKEN,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
    path: str = "/api/maintenance/upgrade-schema",
) -> dict:
    headers = [(b"x-launcher-local", b"1")] if with_header else []
    if token is not None:
        headers.append((b"x-launcher-token", token.encode("utf-8")))
    if extra_headers:
        headers.extend(extra_headers)
    return {"type": "http", "method": "POST",
            "path": path,
            "headers": headers, "client": (host, 12345)}


def _call_next(_request):
    async def inner(_request):
        return JSONResponse({"ok": True}, status_code=200)
    return inner(_request)


def test_launcher_local_predicate(monkeypatch):
    """非局域网 + 标记头 + 令牌 + 回环才认；缺一不可。"""
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    monkeypatch.setenv("JIANJI_LAUNCHER_TOKEN", TOKEN)

    assert _launcher_local(Request(_maint_scope())) is True
    assert _launcher_local(Request(_maint_scope(with_header=False))) is False
    # 没带令牌头 / 令牌不对 → 静态头单独不再够用
    assert _launcher_local(Request(_maint_scope(token=None))) is False
    assert _launcher_local(Request(_maint_scope(token="wrong-token"))) is False
    # 非回环来源 → 拒
    assert _launcher_local(Request(_maint_scope(host="192.168.1.5"))) is False
    # 经过反向代理（带转发头）→ 拒，即使对端是 127.0.0.1
    assert _launcher_local(Request(_maint_scope(
        extra_headers=[(b"x-forwarded-for", b"192.168.1.50")]))) is False
    assert _launcher_local(Request(_maint_scope(
        extra_headers=[(b"x-real-ip", b"192.168.1.50")]))) is False

    # 回环地址按 ipaddress 口径：IPv4-mapped / IPv6 长格式也算回环
    assert _launcher_local(Request(_maint_scope(host="::1"))) is True
    assert _launcher_local(Request(_maint_scope(host="::ffff:127.0.0.1"))) is True
    assert _launcher_local(Request(_maint_scope(host="0:0:0:0:0:0:0:1"))) is True

    # 局域网模式 / 没经启动器注入令牌 → 拒
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: True)
    assert _launcher_local(Request(_maint_scope())) is False
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    monkeypatch.delenv("JIANJI_LAUNCHER_TOKEN", raising=False)
    assert _launcher_local(Request(_maint_scope())) is False


def test_launcher_local_passes_auth_middleware(monkeypatch):
    """带启动器标记头与令牌的回环维护请求不再被 AuthMiddleware 401 拦下。"""
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    monkeypatch.setenv("JIANJI_LAUNCHER_TOKEN", TOKEN)
    # 放行分支走 _tracked → 成功后会 flush oplog；测试里把落库那步短路掉
    monkeypatch.setattr(AuthMiddleware, "_flush_oplog",
                        staticmethod(lambda request: None))
    request = Request(_maint_scope())
    mw = AuthMiddleware(object())
    response = asyncio.run(mw.dispatch(request, _call_next))
    assert response.status_code == 200
    body = json.loads(response.body.decode("utf-8"))
    assert body["ok"] is True


def test_middleware_does_not_bypass_forged_static_header(monkeypatch):
    """只伪造 X-Launcher-Local（无令牌）不会命中中间件的启动器旁路。

    空库/未建管理员时中间件本身会放行初始化请求，所以这里不假设最终状态码，
    直接锁住「旁路判据不成立」这一事实：请求会落回常规鉴权流程。
    """
    monkeypatch.setattr("app.core.deployment.lan_mode", lambda: False)
    monkeypatch.setenv("JIANJI_LAUNCHER_TOKEN", TOKEN)
    assert _launcher_local(Request(_maint_scope(token=None))) is False
    assert _launcher_local(Request(_maint_scope(
        token=None, extra_headers=[(b"x-launcher-token", b"")]))) is False