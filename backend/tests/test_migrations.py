# -*- coding: utf-8 -*-
"""BE-02 ② 空库 baseline → head 升级通过。

做法：另建一个全新空库，对它跑 `alembic upgrade head`，再核对 `alembic_version`
等于代码里的 head；跑完删库。这样不依赖主测试库已有什么数据，也不会把测试写入
留在任何库里。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from urllib.parse import urlsplit

import psycopg2

from conftest import BACKEND_ROOT


def _parts():
    return urlsplit(os.environ["JIANJI_DATABASE_URL"])


def _mig_url(parts, dbname: str) -> str:
    """拼一个指向独立库的迁移 URL；口令非空时一并带上，避免连库被拒。"""
    pwd = parts.password or ""
    user = parts.username or "postgres"
    auth = f"{user}:{pwd}" if pwd else user
    host = parts.hostname or "localhost"
    port = parts.port or 5432
    return f"postgresql+psycopg2://{auth}@{host}:{port}/{dbname}"


def _maintenance_conn() -> psycopg2.connection:
    parts = _parts()
    return psycopg2.connect(
        host=parts.hostname or "localhost",
        port=parts.port or 5432,
        user=parts.username or "postgres",
        password=parts.password or None,
        dbname="postgres",
        connect_timeout=5,
    )


def test_upgrade_empty_database_to_head(pg_instance):
    admin = _maintenance_conn()
    admin.autocommit = True
    try:
        with admin.cursor() as cur:
            cur.execute("DROP DATABASE IF EXISTS jianji_mig_test")
            cur.execute("CREATE DATABASE jianji_mig_test ENCODING 'UTF8'")
    finally:
        admin.close()

    old_url = os.environ["JIANJI_DATABASE_URL"]
    parts = _parts()
    mig_url = _mig_url(parts, "jianji_mig_test")
    os.environ["JIANJI_DATABASE_URL"] = mig_url
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(BACKEND_ROOT), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace")
        assert proc.returncode == 0, (
            "alembic upgrade head 失败：\n" + "\n".join((proc.stderr or "").splitlines()[-15:]))

        from alembic.config import Config
        from alembic.script import ScriptDirectory

        cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
        head = ScriptDirectory.from_config(cfg).get_current_head()

        conn = psycopg2.connect(
            host=parts.hostname, port=parts.port,
            user=parts.username or "postgres", password=parts.password or None,
            dbname="jianji_mig_test")
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT version_num FROM alembic_version")
                current = cur.fetchone()[0]
        finally:
            conn.close()
        assert current == head, f"升级后版本 {current} 不等于代码 head {head}"
    finally:
        os.environ["JIANJI_DATABASE_URL"] = old_url
        admin = _maintenance_conn()
        admin.autocommit = True
        try:
            with admin.cursor() as cur:
                cur.execute("DROP DATABASE IF EXISTS jianji_mig_test")
        finally:
            admin.close()


def _run_alembic(target: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", target],
        cwd=str(BACKEND_ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace")
    assert proc.returncode == 0, (
        f"alembic upgrade {target} 失败：\n"
        + "\n".join((proc.stderr or "").splitlines()[-15:]))


def test_upgrade_non_empty_database_to_head(pg_instance):
    """BE-02 ② 非空老库升级：#21 重建 905 在真实数据上回归，不空库 0 行绕过。

    先停在 #21 之前的版本，灌入老形态的书目 + 馆藏，再升到 head，断言 905 已按
    馆藏表重建（地点 / 条码 / 索书号落进对应子字段），且 marc_raw 重新生成。
    """
    admin = _maintenance_conn()
    admin.autocommit = True
    try:
        with admin.cursor() as cur:
            cur.execute("DROP DATABASE IF EXISTS jianji_mig_test2")
            cur.execute("CREATE DATABASE jianji_mig_test2 ENCODING 'UTF8'")
    finally:
        admin.close()

    old_url = os.environ["JIANJI_DATABASE_URL"]
    parts = _parts()
    mig_url = _mig_url(parts, "jianji_mig_test2")
    os.environ["JIANJI_DATABASE_URL"] = mig_url

    conn = None
    try:
        # 先升到 #21 之前，灌入老数据，再继续升级让 b2e6f4a9c7d1 跑到这些行上。
        _run_alembic("a8d4e2f6c0b1")

        conn = psycopg2.connect(
            host=parts.hostname, port=parts.port,
            user=parts.username or "postgres", password=parts.password or None,
            dbname="jianji_mig_test2")
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("INSERT INTO book_libraries (name) VALUES ('测试馆')")
            fields = json.dumps([{"tag": "200", "sf": [["a", "测试书目"]]}])
            cur.execute(
                "INSERT INTO records (library_id, marc_raw, leader, fields, source, "
                "status, class_no, shelf_no, volume) "
                "VALUES (1, %s, %s, %s, 'test', 'AVAILABLE', 'I247', '架位1', '第1卷')",
                (b"", " " * 24, fields))
            cur.execute(
                "INSERT INTO holdings (record_id, library_id, barcode, location, "
                "call_no, status) VALUES (1, 1, 'BC000001', '书库A', 'I247/1', 'AVAILABLE')")
        conn.close()
        conn = None

        _run_alembic("head")

        conn = psycopg2.connect(
            host=parts.hostname, port=parts.port,
            user=parts.username or "postgres", password=parts.password or None,
            dbname="jianji_mig_test2")
        with conn.cursor() as cur:
            cur.execute("SELECT fields, marc_raw FROM records WHERE id = 1")
            fields_raw, marc_raw = cur.fetchone()
        fields = fields_raw if isinstance(fields_raw, list) else json.loads(fields_raw)
        f905 = next((f for f in fields if f["tag"] == "905"), None)
        assert f905 is not None, "重建后 905 字段缺失"
        sf = dict(f905["sf"])
        assert sf.get("a") == "书库A"
        assert sf.get("b") == "BC000001"
        assert sf.get("s") == "I247/1"
        assert marc_raw, "marc_raw 未重新生成"
    finally:
        if conn is not None:
            conn.close()
        os.environ["JIANJI_DATABASE_URL"] = old_url
        admin = _maintenance_conn()
        admin.autocommit = True
        try:
            with admin.cursor() as cur:
                cur.execute("DROP DATABASE IF EXISTS jianji_mig_test2")
        finally:
            admin.close()
