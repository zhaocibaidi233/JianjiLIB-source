# -*- coding: utf-8 -*-
"""MCP 服务器（`app.mcp_server`）真实工具调用回归。

默认后端测试环境不装可选依赖 `mcp`（见 requirements-mcp.lock.txt），本文件用
`pytest.importorskip("mcp")`：主环境跳过，独立 mcpvenv（已安装锁定依赖）实跑。
HTTP 层用 `httpx.MockTransport` 顶掉真实网络（模块自带 `_TRANSPORT` 注入点），
覆盖工具清单、参数/请求头、上传下载落盘、后端错误透传与路径白名单。
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

pytest.importorskip("mcp")

httpx = pytest.importorskip("httpx")

from app import mcp_server as m  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402


@pytest.fixture()
def mock_backend(monkeypatch, tmp_path):
    """把 httpx 请求路由到可编程 handler，并放行 tmp_path 作为本地读写白名单。"""
    monkeypatch.setenv("JIANJI_MCP_ALLOWED_DIRS", str(tmp_path))
    monkeypatch.setenv("JIANJI_API_URL", "http://backend.test")
    monkeypatch.setenv("JIANJI_API_TOKEN", "tok-123")
    seen: list[dict] = []
    responder = {"fn": lambda req: httpx.Response(200, json={"ok": True})}

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read()
        seen.append({
            "method": request.method,
            "url": str(request.url),
            "path": request.url.path,
            "params": dict(request.url.params),
            "headers": dict(request.headers),
            "body": body,
        })
        return responder["fn"](request)

    monkeypatch.setattr(m, "_TRANSPORT", httpx.MockTransport(handler))
    yield seen, responder


def test_tool_list_contains_delivery_async():
    tools = asyncio.run(m.server.list_tools())
    names = {t.name for t in tools}
    assert "import_iso_async" in names
    assert "import_delivery_excel" in names
    assert "import_delivery_excel_async" in names
    assert "list_libraries" in names and "search_records" in names
    assert len(tools) == 19
    async_tool = next(t for t in tools if t.name == "import_delivery_excel_async")
    assert async_tool.annotations is not None
    assert async_tool.annotations.read_only_hint is False


def test_auth_headers_and_search_params(mock_backend):
    seen, responder = mock_backend
    responder["fn"] = lambda req: httpx.Response(200, json={"total": 1, "items": []})

    out = m.search_records(q="测试", library_id=1, active_only=True, page=2, page_size=5)

    assert out == {"total": 1, "items": []}
    call = seen[-1]
    assert call["method"] == "GET"
    assert call["path"] == "/api/records"
    assert call["params"] == {
        "q": "测试", "library_id": "1", "active_only": "true",
        "page": "2", "page_size": "5",
    }
    assert call["headers"]["x-access-token"] == "tok-123"
    assert call["headers"]["authorization"] == "Bearer tok-123"


def test_backend_error_detail_becomes_tool_error(mock_backend):
    seen, responder = mock_backend
    responder["fn"] = lambda req: httpx.Response(
        403, json={"detail": "该角色对『导入导出』模块没有写权限"})

    with pytest.raises(ToolError) as excinfo:
        m.import_delivery_excel_async("placeholder.xlsx") if False else m.list_jobs()
    assert "HTTP 403" in str(excinfo.value)
    assert "没有写权限" in str(excinfo.value)


def test_preview_delivery_and_async_upload_route(mock_backend, tmp_path):
    seen, responder = mock_backend
    xlsx = tmp_path / "清单.xlsx"
    xlsx.write_bytes(b"PK\x03\x04fake-xlsx-bytes")
    responder["fn"] = lambda req: httpx.Response(200, json={"rows": [], "sheet": "Sheet1"})

    preview = m.import_delivery_excel(str(xlsx), create=False, target="records", force=True)
    assert preview["sheet"] == "Sheet1"
    call = seen[-1]
    assert call["path"] == "/api/import/delivery-excel"
    assert call["params"] == {"target": "records", "force": "true"}
    assert b"fake-xlsx-bytes" in call["body"]
    assert b'name="file"' in call["body"]

    responder["fn"] = lambda req: httpx.Response(
        200, json={"job_id": 9, "status": "pending", "library_id": 2})
    out = m.import_delivery_excel_async(
        str(xlsx), target="records", force=False, sheet="Sheet1", header_row=0,
        mapping=json.dumps({"0": "barcode"}), new_library_name="新库",
        barcode_digits="[8]")
    assert out["job_id"] == 9
    call = seen[-1]
    assert call["path"] == "/api/jobs/import-delivery-excel"
    assert call["params"] == {
        "target": "records", "sheet": "Sheet1", "header_row": "0",
        "mapping": '{"0": "barcode"}', "new_library_name": "新库",
        "barcode_digits": "[8]",
    }
    assert "force" not in call["params"]        # False 布尔不下发


def test_import_iso_async_route(mock_backend, tmp_path):
    seen, responder = mock_backend
    iso = tmp_path / "a.iso"
    iso.write_bytes(b"01123")
    responder["fn"] = lambda req: httpx.Response(200, json={"job_id": 3, "status": "pending"})

    assert m.import_iso_async(str(iso), target="records", library_id=1)["job_id"] == 3
    assert seen[-1]["path"] == "/api/jobs/import-iso"


def test_export_iso_writes_file(mock_backend, tmp_path):
    seen, responder = mock_backend
    out_path = tmp_path / "sub" / "out.iso"

    def respond(req):
        return httpx.Response(
            200, content=b"ISO-BYTES",
            headers={"X-Count": "2", "X-Skipped": "0",
                     "Content-Disposition": 'attachment; filename="records.iso"'})

    responder["fn"] = respond
    info = m.export_iso(library_id=1, out_path=str(out_path))

    assert seen[-1]["path"] == "/api/export/iso"
    assert info["bytes"] == len(b"ISO-BYTES")
    assert info["count"] == 2
    assert info["suggested_filename"] == "records.iso"
    assert Path(info["path"]) == out_path.resolve()
    assert out_path.read_bytes() == b"ISO-BYTES"


def test_path_whitelist_blocks_outside_and_missing_file(mock_backend, tmp_path):
    outside = Path("/etc/hosts")
    with pytest.raises(ToolError) as excinfo:
        m.preview_iso(str(outside))
    assert "允许目录" in str(excinfo.value)

    with pytest.raises(ToolError) as excinfo:
        m.preview_iso(str(tmp_path / "nope.iso"))
    assert "不存在" in str(excinfo.value)


def test_get_job_and_dedup_routes(mock_backend):
    seen, responder = mock_backend
    responder["fn"] = lambda req: httpx.Response(200, json={"id": 5, "status": "done"})
    assert m.get_job(5)["status"] == "done"
    assert seen[-1]["path"] == "/api/jobs/5"

    with pytest.raises(ToolError):
        m.dedup()
    assert len(seen) == 1  # 参数校验失败不发请求
