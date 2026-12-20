# -*- coding: utf-8 -*-
"""性能基准脚本（阶段 8）。

在独立的 `jianji_bench` 库中构造模拟馆藏数据集（书目 / 馆藏 / 读者），通过真实
FastAPI 应用（TestClient，走完整中间件与权限链）测量常用接口的延迟、SQL 耗时、
慢查询数量、CPU 与内存峰值；不触碰业务库 `jianji`。

用法（在 backend 目录下）：
    python scripts/benchmark_perf.py --records 10000 --holdings 50000 --label 1w
    python scripts/benchmark_perf.py --records 50000 --holdings 250000 --label 5w
    python scripts/benchmark_perf.py --records 100000 --holdings 500000 --label 10w

环境变量：
    JIANJI_BENCH_ADMIN_URL  管理连接串（默认 postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/postgres）
    JIANJI_BENCH_PASSWORD   PG 密码（默认取 URL 中的密码）
输出：JSON 结果写到 `--out`（默认 docs/optimization/benchmark-<label>.json）。
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
try:  # `resource` 只在类 Unix 上提供；Windows 上导入会直接 ModuleNotFoundError。
    import resource  # type: ignore
except ImportError:  # pragma: no cover - Windows 分支
    resource = None  # type: ignore
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import text as _text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))
BENCH_DB = "jianji_bench"
DEFAULT_ADMIN_URL = "postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/postgres"


def _psycopg_dsn(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("+psycopg2", "")


def _prepare_database(admin_url: str) -> str:
    import psycopg2
    conn = psycopg2.connect(_psycopg_dsn(admin_url))
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()", (BENCH_DB,))
        cur.execute(f'DROP DATABASE IF EXISTS "{BENCH_DB}"')
        cur.execute(f'CREATE DATABASE "{BENCH_DB}" ENCODING \'UTF8\' TEMPLATE template0')
    conn.close()
    bench_url = admin_url.rsplit("/", 1)[0] + f"/{BENCH_DB}"
    env = {**os.environ, "JIANJI_DATABASE_URL": bench_url}
    cp = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                        cwd=str(BACKEND_ROOT), env=env, capture_output=True, text=True)
    if cp.returncode != 0:
        raise RuntimeError("迁移失败：" + (cp.stderr or cp.stdout)[-1500:])
    return bench_url


def _seed(bench_url: str, records: int, holdings: int, readers: int) -> float:
    import psycopg2
    t0 = time.perf_counter()
    conn = psycopg2.connect(_psycopg_dsn(bench_url))
    conn.autocommit = False
    with conn.cursor() as cur:
        cur.execute("INSERT INTO book_libraries (id, name, note, created_at) "
                    "VALUES (1, '基准测试库', NULL, now())")
        cur.execute("SELECT setval('book_libraries_id_seq', 1, true)")
        cur.execute(
            """
            INSERT INTO records (
                library_id, marc_raw, leader, fields, source, isbn_norm, title_norm,
                title_pinyin, title_pinyin_initials, author_norm, year, class_no,
                created_by, created_at, updated_at)
            SELECT 1, ''::bytea, repeat(' ', 24),
                   jsonb_build_array(jsonb_build_object(
                       'tag', '200', 'sf',
                       jsonb_build_array(jsonb_build_array('a', '图书馆藏精选 第' || g || '卷')))),
                   'bench',
                   lpad((9787000000000 + g)::text, 13, '0'),
                   '图书馆藏精选 第' || g || '卷',
                   'tushuguanzangjingxuan di' || g || 'juan',
                   'tsgz jx' || g,
                   '作者' || (g %% 500),
                   1950 + (g %% 75),
                   (ARRAY['I247','TP312','K825','O13','H319','B84','G40','J90'])[1 + (g %% 8)],
                   'bench', now(), now()
            FROM generate_series(1, %s) g
            """, (records,))
        cur.execute("SELECT setval('records_id_seq', %s, true)", (records,))
        cur.execute(
            """
            INSERT INTO holdings (record_id, library_id, barcode, location, call_no, status, created_at)
            SELECT ((g - 1) %% %s) + 1, 1,
                   'B' || lpad(g::text, 9, '0'),
                   '一楼书库',
                   (ARRAY['I247','TP312','K825','O13','H319','B84','G40','J90'])[1 + (g %% 8)] || '/' || g,
                   'AVAILABLE', now()
            FROM generate_series(1, %s) g
            """, (records, holdings))
        cur.execute("SELECT setval('holdings_id_seq', %s, true)", (holdings,))
        cur.execute(
            """
            INSERT INTO readers (library_id, card_no, name, reader_type, grade, class_name,
                                 status, created_at, updated_at)
            SELECT 1, 'R' || lpad(g::text, 6, '0'), '读者' || g, 'student',
                   '三年级', '三年级' || ((g %% 12) + 1) || '班', 'ACTIVE', now(), now()
            FROM generate_series(1, %s) g
            """, (readers,))
        cur.execute("SELECT setval('readers_id_seq', %s, true)", (readers,))
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("ANALYZE records; ANALYZE holdings; ANALYZE readers;")
    conn.commit()
    conn.close()
    return time.perf_counter() - t0


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    rows = sorted(values)
    idx = max(0, min(len(rows) - 1, math.ceil(p / 100.0 * len(rows)) - 1))
    return rows[idx]


def _rss_mb() -> float:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    if resource is not None:
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    return 0.0


#: 代表性热查询（SQL 层口径，对应 /stats/overview 与 /stats/breakdown 的聚合扫描）。
#: 这里只下推纯 SQL 做 EXPLAIN ANALYZE，用于核对计划选路与实际行数，不重复 ORM 校验。
_EXPLAIN_QUERIES = [
    ("overview 聚合（holdings × records 计数）",
     "SELECT count(*) FROM holdings h JOIN records r ON r.id = h.record_id"),
    ("breakdown 分类聚合（按 class_no 分组）",
     "SELECT r.class_no, count(*) FROM holdings h JOIN records r "
     "ON r.id = h.record_id GROUP BY r.class_no"),
]


def _explain_analyze(engine) -> list[dict[str, object]]:
    """对代表性热查询跑 EXPLAIN ANALYZE，抽取计划/执行耗时与实际行数。

    输出只做 SQL 层参考；应用层开销（鉴权、序列化、ORM 往返）仍以接口计时为准。
    任何一条解释失败都记为 ``ok=False`` 并继续，不让基准整体崩掉。
    """
    import re as _re

    out: list[dict[str, object]] = []
    with engine.connect() as conn:
        for label, sql in _EXPLAIN_QUERIES:
            entry: dict[str, object] = {"name": label, "ok": True}
            try:
                rows = conn.execute(
                    _text("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + sql)
                ).scalars().all()
                plan = "\n".join(rows)
                plan_ms = _re.search(r"Planning Time:\s*([\d.]+)\s*ms", plan)
                exec_ms = _re.search(r"Execution Time:\s*([\d.]+)\s*ms", plan)
                rows_m = _re.search(r"rows=(\d+)", plan)
                entry["planning_ms"] = float(plan_ms.group(1)) if plan_ms else None
                entry["execution_ms"] = float(exec_ms.group(1)) if exec_ms else None
                entry["rows"] = int(rows_m.group(1)) if rows_m else None
                entry["plan"] = plan.splitlines()[-1][:200]
            except Exception as exc:  # noqa: BLE001 - 解释失败不拖垮基准
                entry["ok"] = False
                entry["detail"] = str(exc)[:300]
            out.append(entry)
    return out


class SqlProbe:
    """挂在 SQLAlchemy engine 上统计每条 SQL 的执行时间与慢查询。"""

    def __init__(self, engine, slow_ms: float = 100.0):
        from sqlalchemy import event
        self.engine = engine
        self.slow_ms = slow_ms
        self.times: list[float] = []
        self.slow = 0

        @event.listens_for(engine, "before_cursor_execute")
        def _before(conn, cursor, statement, parameters, context, executemany):
            conn.info.setdefault("_bench_start", []).append(time.perf_counter())

        @event.listens_for(engine, "after_cursor_execute")
        def _after(conn, cursor, statement, parameters, context, executemany):
            stack = conn.info.get("_bench_start")
            if stack:
                start = stack.pop()
                ms = (time.perf_counter() - start) * 1000.0
                self.times.append(ms)
                if ms > self.slow_ms:
                    self.slow += 1

    def reset(self) -> None:
        self.times.clear()
        self.slow = 0


def _measure(client, probe: SqlProbe, label: str, fn, iterations: int) -> dict:
    fn()   # 预热：避免首次连接 / 计划缓存影响
    probe.reset()
    latencies: list[float] = []
    cpu0 = time.process_time()
    t0 = time.perf_counter()
    for _ in range(iterations):
        s = time.perf_counter()
        response = fn()
        latencies.append((time.perf_counter() - s) * 1000.0)
        if getattr(response, "status_code", 200) >= 400:
            raise RuntimeError(f"{label} 返回 {response.status_code}: {response.text[:300]}")
    wall = time.perf_counter() - t0
    cpu_ms = (time.process_time() - cpu0) * 1000.0
    sql_total = sum(probe.times)
    queries = len(probe.times)
    return {
        "name": label,
        "iterations": iterations,
        "ok": True,
        "avg_ms": round(sum(latencies) / len(latencies), 2),
        "p50_ms": round(_pct(latencies, 50), 2),
        "p95_ms": round(_pct(latencies, 95), 2),
        "p99_ms": round(_pct(latencies, 99), 2),
        "max_ms": round(max(latencies), 2),
        "sql_total_ms_per_call": round(sql_total / iterations, 2),
        "sql_queries_per_call": round(queries / iterations, 2),
        "sql_slow_queries": probe.slow,
        "cpu_ms_per_call": round(cpu_ms / iterations, 2),
        "wall_s": round(wall, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=int, default=10000)
    ap.add_argument("--holdings", type=int, default=50000)
    ap.add_argument("--readers", type=int, default=2000)
    ap.add_argument("--iterations", type=int, default=30)
    ap.add_argument("--label", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--keep-db", action="store_true")
    args = ap.parse_args()
    label = args.label or f"{args.records}-{args.holdings}"
    out_path = Path(args.out) if args.out else BACKEND_ROOT.parent / "docs" / "optimization" / f"benchmark-{label}.json"

    admin_url = os.environ.get("JIANJI_BENCH_ADMIN_URL", DEFAULT_ADMIN_URL)
    bench_url = _prepare_database(admin_url)
    seed_seconds = _seed(bench_url, args.records, args.holdings, args.readers)

    os.environ["JIANJI_DATABASE_URL"] = bench_url
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # 确保配置缓存不被先前进程环境影响；必须在导入 app 前设置。
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.db import SessionLocal, engine
    from app.services import auth as auth_svc

    db = SessionLocal()
    admin = auth_svc.seed_first_admin(db, username="benchadmin", password="BenchPass123!")
    token = auth_svc.create_session(db, admin)
    db.close()
    headers = {"Authorization": f"Bearer {token}"}

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["借书证号", "姓名"])
    for i in range(1, 2001):
        ws.append([f"IMP{i:06d}", f"导入读者{i}"])
    buf = io.BytesIO()
    wb.save(buf)
    import_xlsx = buf.getvalue()

    probe = SqlProbe(engine)
    results: list[dict] = []
    with TestClient(create_app()) as client:
        def seq_barcode() -> str:
            return seq_barcode.i  # type: ignore[attr-defined]
        seq_barcode.i = 1  # type: ignore[attr-defined]

        def borrow_call():
            # 单次借书：计时只包 borrow；随即归还以恢复读者配额（归还不计时），
            # 这样每轮都测相同起点下的借书事务。
            barcode = f"B{seq_barcode():09d}"
            r = client.post("/api/circulation/borrow", json={"library_id": 1, "card_no": "R000001", "barcode": barcode}, headers=headers)
            seq_barcode.i += 1
            if r.status_code < 400:
                client.post("/api/circulation/return", json={"library_id": 1, "barcode": barcode}, headers=headers)
            return r

        def borrow_return_pair():
            barcode = f"B{seq_barcode():09d}"
            r = client.post("/api/circulation/borrow", json={"library_id": 1, "card_no": "R000001", "barcode": barcode}, headers=headers)
            if r.status_code >= 400:
                return r
            r2 = client.post("/api/circulation/return", json={"library_id": 1, "barcode": barcode}, headers=headers)
            seq_barcode.i += 1
            return r2

        n = args.iterations
        results.append(_measure(client, probe, "图书检索 q（题名关键词）",
                                lambda: client.get("/api/records", params={"q": "图书馆藏精选 第500卷", "page_size": 20}, headers=headers), n))
        results.append(_measure(client, probe, "编目检索 POST /cataloging/search",
                                lambda: client.post("/api/cataloging/search", json={"q": "图书馆藏精选", "limit": 20}, headers=headers), n))
        results.append(_measure(client, probe, "ISBN 精确检索",
                                lambda: client.get("/api/records", params={"isbn": "9787000000500", "page_size": 20}, headers=headers), n))
        results.append(_measure(client, probe, "条码检索 /circulation/item",
                                lambda: client.get("/api/circulation/item", params={"barcode": "B000000123"}, headers=headers), n))
        results.append(_measure(client, probe, "读者检索 /circulation/reader",
                                lambda: client.get("/api/circulation/reader", params={"card_no": "R000123"}, headers=headers), n))
        results.append(_measure(client, probe, "读者列表检索 q",
                                lambda: client.get("/api/readers", params={"q": "读者123", "page_size": 20}, headers=headers), n))
        results.append(_measure(client, probe, "分页查询（第 50 页）",
                                lambda: client.get("/api/records", params={"page": 50, "page_size": 50}, headers=headers), n))
        results.append(_measure(client, probe, "借书 borrow",
                                borrow_call, n))
        results.append(_measure(client, probe, "借书+还书一组",
                                borrow_return_pair, n))
        results.append(_measure(client, probe, "借阅记录列表",
                                lambda: client.get("/api/circulation/loans", params={"status": "all", "page": 1, "page_size": 20}, headers=headers), n))
        results.append(_measure(client, probe, "流通统计 /circulation/stats",
                                lambda: client.get("/api/circulation/stats", headers=headers), n))
        results.append(_measure(client, probe, "统计总览 /stats/overview",
                                lambda: client.get("/api/stats/overview", headers=headers), n))
        results.append(_measure(client, probe, "分类分布 /stats/breakdown",
                                lambda: client.get("/api/stats/breakdown", params={"dim": "classify"}, headers=headers), n))

        # 批量导入：2000 行读者 xlsx（单次，导入会真实写入）
        import_lat: list[float] = []
        import_ok = True
        import_detail = ""
        for attempt in range(1, 4):
            body = import_xlsx if attempt == 1 else _rebuild_import(attempt)
            probe.reset()
            s = time.perf_counter()
            r = client.post("/api/readers/import", headers=headers,
                            files={"file": (f"bench-{attempt}.xlsx", body,
                                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                            data={"library_id": "1"})
            import_lat.append((time.perf_counter() - s) * 1000.0)
            if r.status_code >= 400:
                import_ok = False
                import_detail = r.text[:300]
                break
        if import_ok:
            results.append({
                "name": "批量导入读者 xlsx（2000 行/批，3 批）",
                "iterations": len(import_lat),
                "ok": True,
                "avg_ms": round(sum(import_lat) / len(import_lat), 2),
                "p50_ms": round(_pct(import_lat, 50), 2),
                "p95_ms": round(_pct(import_lat, 95), 2),
                "p99_ms": round(_pct(import_lat, 99), 2),
                "max_ms": round(max(import_lat), 2),
                "sql_total_ms_per_call": round(sum(probe.times) / len(import_lat), 2),
                "sql_queries_per_call": round(len(probe.times) / len(import_lat), 2),
                "sql_slow_queries": probe.slow,
                "cpu_ms_per_call": None,
                "wall_s": round(sum(import_lat) / 1000.0, 2),
            })
        else:
            results.append({"name": "批量导入读者 xlsx", "iterations": len(import_lat), "ok": False,
                            "detail": import_detail})

        pool_status = engine.pool.status()

    explain = _explain_analyze(engine)

    report = {
        "label": label,
        "dataset": {"records": args.records, "holdings": args.holdings, "readers": args.readers},
        "label_text": f"{args.records} 条书目 / {args.holdings} 册馆藏 / {args.readers} 位读者",
        "seed_seconds": round(seed_seconds, 2),
        "iterations": args.iterations,
        "slow_query_threshold_ms": probe.slow_ms,
        "rss_peak_mb": _rss_mb(),
        "db_pool_status": pool_status,
        "explain_analyze": explain,
        "results": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n== 基准 {report['label_text']}（造数 {report['seed_seconds']}s，RSS 峰值 {report['rss_peak_mb']}MB）")
    print(f"{'场景':<38} {'avg':>8} {'p95':>8} {'p99':>8} {'SQL/次':>8} {'慢查询':>6}")
    for row in results:
        if not row.get("ok"):
            print(f"{row['name']:<38} FAILED {row.get('detail', '')[:80]}")
            continue
        print(f"{row['name']:<38} {row['avg_ms']:>7.1f}ms {row['p95_ms']:>7.1f}ms "
              f"{row['p99_ms']:>7.1f}ms {row['sql_total_ms_per_call']:>7.1f}ms {row['sql_slow_queries']:>6}")
    print(f"连接池：{pool_status}")
    print(f"结果已写入 {out_path}")

    if not args.keep_db:
        import psycopg2
        conn = psycopg2.connect(_psycopg_dsn(admin_url))
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (BENCH_DB,))
            cur.execute(f'DROP DATABASE IF EXISTS "{BENCH_DB}"')
        conn.close()
    return 0


def _rebuild_import(batch: int) -> bytes:
    """后续批次换一段证号，避免与上一批唯一约束冲突。"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["借书证号", "姓名"])
    base = batch * 100000
    for i in range(1, 2001):
        ws.append([f"IMP{base + i:06d}", f"导入读者{base + i}"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


if __name__ == "__main__":
    raise SystemExit(main())