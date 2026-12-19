# -*- coding: utf-8 -*-
"""BE-05 请求耗时 / 错误日志，与来源网段白名单拦截。

覆盖：
- 未配置白名单时非回环来源放行；配置后非白名单来源 403；
- 慢请求（超阈值）记 WARNING，带请求 id / 路径 / 状态 / 耗时；
- 未捕获异常记 ERROR，带完整堆栈与请求 id，且异常原样抛出。
"""
from __future__ import annotations

import asyncio
import json
import logging

import pytest
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.deployment import ip_allowed, source_allowed
from app.main import AuthMiddleware, ObservabilityMiddleware


def _scope(host: str) -> dict:
    return {"type": "http", "method": "GET", "path": "/api/records",
            "headers": [], "client": (host, 12345)}


def test_source_allowed_when_unconfigured(monkeypatch):
    """未配置白名单：非回环来源放行（保持既有行为）。"""
    monkeypatch.delenv("JIANJI_ALLOWED_CIDRS", raising=False)
    assert ip_allowed("8.8.8.8") is True
    assert source_allowed(_scope("8.8.8.8")) is True


def test_source_blocked_outside_cidr(monkeypatch):
    """配置白名单后：网段外来源被 403，网段内放行。"""
    monkeypatch.setenv("JIANJI_ALLOWED_CIDRS", "192.168.1.0/24,10.0.0.5")
    assert ip_allowed("192.168.1.7") is True
    assert ip_allowed("10.0.0.5") is True
    assert ip_allowed("8.8.8.8") is False
    assert source_allowed(_scope("8.8.8.8")) is False


def _call_next(_request):
    async def inner(_request):
        return JSONResponse({"ok": True}, status_code=200)
    return inner(_request)


def test_auth_middleware_rejects_non_whitelist(monkeypatch):
    """AuthMiddleware 最前面：非白名单来源直接 403，不进身份解析。"""
    monkeypatch.setenv("JIANJI_ALLOWED_CIDRS", "192.168.1.0/24")
    request = Request(_scope("203.0.113.9"))
    mw = AuthMiddleware(object())
    response = asyncio.run(mw.dispatch(request, _call_next))
    assert response.status_code == 403
    body = json.loads(response.body.decode("utf-8"))
    assert "网段" in body["detail"]


def test_observability_logs_slow_request(monkeypatch, caplog):
    """超阈值请求记 WARNING，带 rid / 路径 / 状态 / 耗时。"""
    monkeypatch.setattr("app.main.SLOW_REQUEST_SECONDS", 0.0)
    caplog.set_level(logging.WARNING, logger="app.main")

    request = Request({**_scope("127.0.0.1"),
                      "headers": [(b"x-request-id", b"rid-test-001")]})
    mw = ObservabilityMiddleware(object())
    response = asyncio.run(mw.dispatch(request, _call_next))

    assert response.status_code == 200
    records = [r for r in caplog.records if r.message.startswith("[slow]")]
    assert records, "慢请求未记日志"
    msg = records[0].message
    assert "rid-test-001" in msg and "/api/records" in msg and "status=200" in msg


def test_observability_logs_unhandled_exception(caplog):
    """未捕获异常记 ERROR（含堆栈与 rid），并原样抛出。"""
    caplog.set_level(logging.ERROR, logger="app.main")

    async def boom(_request):
        raise RuntimeError("boom-observability")

    request = Request({**_scope("127.0.0.1"),
                       "headers": [(b"x-request-id", b"rid-err-001")]})
    mw = ObservabilityMiddleware(object())
    with pytest.raises(RuntimeError, match="boom-observability"):
        asyncio.run(mw.dispatch(request, boom))

    records = [r for r in caplog.records if r.message.startswith("[error]")]
    assert records, "未捕获异常未记日志"
    assert records[0].exc_info is not None
    assert "rid-err-001" in records[0].message
