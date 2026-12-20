# -*- coding: utf-8 -*-
"""pytest 公共夹具：临时 PostgreSQL 实例 + 会话/隔离。

## 连接串来源

1. `JIANJI_DATABASE_URL` 已设置（CI 的 postgres service 容器 / 外部测试库）→ 直接使用，
   本夹具不负责启停；
2. 未设置 → 在系统临时目录下用便携 PG 起一个临时实例（端口 55432，避开运维线常用
   端口），建库并跑 `alembic upgrade head`，会话结束后停止并清理数据目录。

## 隔离口径

- 每个测试函数一条新会话；测试结束一律 rollback + close，不保留写入数据。
- 涉及真实并发（多线程各自开会话）的用例在自己的事务里提交，夹具按函数回滚。
- 测试**不依赖既有生产数据**：需要书目/馆藏/读者时由夹具助手现场造。

## 为什么 PG 实例在模块级启动

`app.db` 在 import 时就按环境变量建引擎；必须在任何 `app.*` 导入之前把
`JIANJI_DATABASE_URL` 定下来，否则引擎会绑到默认的 localhost:5432。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

#: 便携 PG 二进制目录：环境变量 JIANJI_PG_BIN 优先；未设置时回退到 PATH 中的
#: initdb / pg_ctl（不再硬编码任何个人本机路径）。CI 走 service 容器，
#: 这里的值不会被用到。
def _pg_bin() -> Path:
    return Path(os.environ.get("JIANJI_PG_BIN", "pgsql/bin"))


def _resolve_tool(name: str) -> str:
    tool = _pg_bin() / name
    if tool.exists():
        return str(tool)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"找不到 PostgreSQL 工具 {name}（请设置 JIANJI_PG_BIN 或提供 JIANJI_DATABASE_URL）")


def _run(cmd: list[str], *, cwd: Path | None = None, env: dict | None = None,
         check: bool = True, timeout: float | None = 300) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=str(cwd or BACKEND_ROOT), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)
    if check and proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").splitlines()[-12:])
        raise RuntimeError(f"命令失败：{cmd}\n{tail}")
    return proc


def _free_port(preferred: int) -> int:
    """挑一个本机空闲端口：先用偏好端口，被占就从 55500 起顺次找。"""
    import socket

    for candidate in [preferred, *range(55500, 55600)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", candidate))
                return candidate
            except OSError:
                continue
    raise RuntimeError("找不到空闲端口")


def _start_temp_pg() -> dict:
    """起临时 PG 实例，返回连接信息。调用方负责收尾（见 _stop_temp_pg）。"""
    import tempfile

    port = _free_port(int(os.environ.get("JIANJI_TEST_PG_PORT", "55432")))
    data_dir = Path(tempfile.gettempdir()) / f"jianji-test-pg-{os.getpid()}"
    if data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    initdb = _resolve_tool("initdb.exe")
    _run([initdb, "-D", str(data_dir), "-U", "postgres", "--auth=trust",
          "-E", "UTF8", "--locale=C", "--no-sync"])

    pg_ctl = _resolve_tool("pg_ctl.exe")
    log_file = data_dir / "postgresql.log"
    # Windows 坑：用 capture_output 时，pg_ctl 派生出的 postgres 服务进程会继承
    # stdout/stderr 管道句柄，subprocess.run 会一直等管道 EOF 而挂死（实测 18 分钟
    # 不返回，库都没建出来）。这里改成 DEVNULL（服务端日志本来就走 -l 写文件），
    # 失败时读日志尾部报错。
    started = subprocess.run(
        [pg_ctl, "-D", str(data_dir), "-l", str(log_file), "-w",
         "-o", f"-p {port} -c listen_addresses=127.0.0.1", "start"],
        cwd=str(BACKEND_ROOT), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
    )
    if started.returncode != 0:
        tail = ""
        if log_file.exists():
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            tail = "\n".join(lines[-12:])
        raise RuntimeError(f"临时 PostgreSQL 启动失败：\n{tail}")

    # 等实例可接受连接
    pg_isready = _resolve_tool("pg_isready.exe")
    for _ in range(30):
        proc = subprocess.run([pg_isready, "-h", "127.0.0.1", "-p", str(port),
                               "-U", "postgres"], capture_output=True, text=True)
        if proc.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError("临时 PostgreSQL 启动超时")

    createdb = _resolve_tool("createdb.exe")
    _run([createdb, "-h", "127.0.0.1", "-p", str(port), "-U", "postgres",
          "jianji_test"])

    url = f"postgresql+psycopg2://postgres@127.0.0.1:{port}/jianji_test"
    os.environ["JIANJI_DATABASE_URL"] = url
    return {"data_dir": data_dir, "port": port, "url": url, "managed": True}


def _stop_temp_pg(info: dict) -> None:
    if not info.get("managed"):
        return
    try:
        pg_ctl = _resolve_tool("pg_ctl.exe")
        _run([pg_ctl, "-D", str(info["data_dir"]), "-m", "fast", "-w", "stop"],
             check=False)
    finally:
        shutil.rmtree(info["data_dir"], ignore_errors=True)


def _prepare_pg() -> dict:
    """模块级：确定连接串；外部直连则不管启停，否则起临时 PG。"""
    managed = not os.environ.get("JIANJI_DATABASE_URL")
    info: dict = {"managed": managed}
    if managed:
        info.update(_start_temp_pg())
    else:
        info["url"] = os.environ["JIANJI_DATABASE_URL"]
    return info


PG_INFO = _prepare_pg()


def _apply_migrations() -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    _run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env)


@pytest.fixture(scope="session")
def pg_instance(request):
    """会话级数据库：外部连接串直连；否则临时 PG 已在模块级起好。"""
    _apply_migrations()
    request.addfinalizer(lambda: _stop_temp_pg(PG_INFO))
    return PG_INFO


@pytest.fixture(scope="session")
def db_engine(pg_instance):
    """会话级引擎（与运行时同一套连接池参数）。"""
    from app.db import engine
    return engine


#: 每个测试前后清空的业务表（按依赖顺序列出；TRUNCATE CASCADE 兜底外键）。
#: 并发用例在各自会话里 commit，夹具会话的 rollback 清不掉，所以显式截断。
_BUSINESS_TABLES = [
    "oplog_outbox", "operation_audit_logs", "login_audit_logs",
    "record_logs", "agent_audit_logs", "agent_tokens", "loans", "reservations",
    "holdings", "records", "readers", "jobs", "callno_counters", "book_libraries",
    "user_sessions", "registration_requests", "users", "roles",
    # 以下为此前遗漏的业务表，未清理会让用例互相污染（如上一用例遗留的 settings / sources）
    "acquisition_requests", "class_loan_items", "class_loans", "clc_classes",
    "inventory_scans", "inventory_sessions", "library_transfers",
    "reader_accounts", "reader_sessions", "recommendations",
    "seat_areas", "seat_bookings", "seats", "settings", "sources", "subject_terms",
    "res.resource_libraries", "res.resource_records", "preview_cache",
]


@pytest.fixture(autouse=True)
def _clean_between_tests(db):
    """测试前后清空业务表，保证用例互不依赖、也不依赖既有生产数据。"""
    from sqlalchemy import text

    def _truncate():
        db.execute(text(
            "TRUNCATE " + ", ".join(_BUSINESS_TABLES) + " RESTART IDENTITY CASCADE"))
        db.commit()
        # 登录态判定有 5s 进程缓存（api/auth.py）：用例间清空 users 后若不清缓存，
        # 下一个用例刚 seed 完管理员仍会读到「未开启登录」而匿名放行。
        from app.api.auth import invalidate_auth_cache
        invalidate_auth_cache()

    _truncate()
    yield
    _truncate()


@pytest.fixture()
def db(db_engine):
    """函数级会话：结束回滚关闭，不保留测试写入。"""
    from app.db import SessionLocal
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ---------------------------------------------------------------------------
#  造数助手（不依赖既有生产数据）
# ---------------------------------------------------------------------------

def make_library(db, name: str = "测试图书库"):
    """造一个图书库，返回 ORM。"""
    from app.models import BookLibrary
    lib = BookLibrary(name=name)
    db.add(lib)
    db.flush()
    return lib


def make_record(db, library_id: int, *, title: str = "测试书目",
                barcode: str | None = None, class_no: str = "I247",
                author: str | None = None, year: int | None = None,
                source: str = "test"):
    """造一条书目 + 一条在架馆藏（最小字段集），返回 (record, holding)。"""
    from datetime import datetime, timezone

    from app.models import HoldingORM, RecordORM

    fields = [
        {"tag": "200", "sf": [["a", title]]},
        {"tag": "690", "sf": [["a", class_no]]},
    ]
    record = RecordORM(
        library_id=library_id,
        marc_raw=b"",
        leader=" " * 24,
        fields=fields,
        source=source,
        title_norm=title,
        class_no=class_no,
        author_norm=author,
        year=year,
        created_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    code = barcode or f"BC{record.id:06d}"
    holding = HoldingORM(
        record_id=record.id, library_id=library_id, barcode=code,
        accession_no=code, acquired_at=datetime.now(timezone.utc),
        call_no=f"{class_no}/1", status="AVAILABLE",
    )
    db.add(holding)
    db.flush()
    return record, holding


def make_reader(db, library_id: int, *, card_no: str = "R0001",
                name: str = "测试读者", reader_type: str = "student"):
    """造一个正常状态读者，返回 ORM。"""
    from app.models import ReaderORM

    reader = ReaderORM(
        library_id=library_id, card_no=card_no, name=name,
        reader_type=reader_type, status="ACTIVE",
    )
    db.add(reader)
    db.flush()
    return reader
