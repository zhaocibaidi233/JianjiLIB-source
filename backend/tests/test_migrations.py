# -*- coding: utf-8 -*-
"""BE-02 ② 空库 baseline → head 升级通过。

做法：另建一个全新空库，对它跑 `alembic upgrade head`，再核对 `alembic_version`
等于代码里的 head；跑完删库。这样不依赖主测试库已有什么数据，也不会把测试写入
留在任何库里。
"""
from __future__ import annotations

import os
import subprocess
import sys
from urllib.parse import urlsplit

import psycopg2

from conftest import BACKEND_ROOT


def _maintenance_conn() -> psycopg2.connection:
    url = os.environ["JIANJI_DATABASE_URL"]
    parts = urlsplit(url)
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
    parts = urlsplit(old_url)
    mig_url = f"postgresql+psycopg2://{parts.username or 'postgres'}@{parts.hostname}:{parts.port}/jianji_mig_test"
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
